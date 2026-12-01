"""Layer 03 & Section 06 router: Hybrid AI proposal, propositional logic, datasets & SSM training."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from app.config import MANUAL_REPEATABILITY_95_MM, MPT_REPEATABILITY_MM, get_meshes_dir
from app.database import get_db
from app.geometry.landmarks import auto_estimate_landmarks
from app.geometry.mesh_io import load_mesh, parse_obj_text, parse_ply_bytes, parse_stl_bytes, save_mesh
from app.geometry.mesh_repair import repair_mesh
from app.geometry.rectification import apply_rectification, compute_delta_metrics
from app.geometry.registration import register_to_canonical_grid
from app.ml.rules_engine import diagnose_and_recommend, propose_tier0_params
from app.ml.ssm_engine import predict_with_ssm, train_ssm_model
from app.ml.synthetic_data import generate_synthetic_up_rp_pairs
from app.models import ModelArtifact, RectificationRevision, TrainingPair
from app.schemas import (
    AiProposalRequest,
    RectificationRevisionOut,
    SyntheticDatasetRequest,
    TrainModelRequest,
    TroubleshootRequest,
)
from app.services import (
    case_to_meta_dict,
    get_case_or_404,
    get_latest_landmark_set,
    get_latest_mesh_asset,
    get_latest_revision,
    store_case_mesh,
)
from app.upload_guard import read_upload_bounded, validate_mesh_budget

router = APIRouter(tags=["Layer 3: Hybrid AI & Data Lab"])


def _select_model_artifact(db: Session, level: str, preferred_tier: str) -> ModelArtifact | None:
    if preferred_tier == "tier0_rules":
        return None
    q = db.query(ModelArtifact).filter(
        ModelArtifact.amputation_level == level,
        ModelArtifact.is_active == True,
        ModelArtifact.artifact_path.like("%.npz"),
    )
    if preferred_tier in ("tier1_pca_adm", "tier2_bayesian_ssm"):
        return q.filter(ModelArtifact.tier == preferred_tier).order_by(desc(ModelArtifact.id)).first()
    # Auto: prefer Tier 2 if available, else Tier 1
    t2 = q.filter(ModelArtifact.tier == "tier2_bayesian_ssm").order_by(desc(ModelArtifact.id)).first()
    if t2:
        return t2
    return q.filter(ModelArtifact.tier == "tier1_pca_adm").order_by(desc(ModelArtifact.id)).first()


@router.post("/api/cases/{case_id}/ai-propose")
async def generate_ai_proposal(
    case_id: int,
    payload: AiProposalRequest,
    db: Session = Depends(get_db),
):
    """Run Tier 0/1/2 Hybrid AI proposal on canonical UP mesh and store editable Revision."""
    case = get_case_or_404(db, case_id)
    canon_asset = get_latest_mesh_asset(db, case_id, "canonical_up")
    if not canon_asset:
        raise HTTPException(status_code=400, detail="Run Layer 2 landmarking & canonical registration first.")

    canon_up = await run_in_threadpool(load_mesh, canon_asset.file_path)
    lm_row = get_latest_landmark_set(db, case_id)
    landmarks = lm_row.landmarks_json if lm_row else None
    meta = case_to_meta_dict(case)

    artifact = _select_model_artifact(db, case.amputation_level, payload.preferred_tier)
    rationale: list[str] = []
    residual_disp = None
    uncertainty_mm = None

    if artifact and Path(artifact.artifact_path).exists():
        pred = await run_in_threadpool(predict_with_ssm, artifact.artifact_path, canon_up, meta)
        tier_used = pred["tier"]
        model_version = pred["model_version"]
        zone_params = pred["zone_params"]
        alignment_params = pred["alignment_params"]
        trimline_params = pred["trimline_params"]
        residual_disp = pred["residual_disp_mm"]
        uncertainty_mm = pred["uncertainty_rmse_mm"]
        rationale.append(
            f"Generato tramite modello addestrato {tier_used} ({model_version}, {artifact.pair_count} coppie UP/RP, "
            f"varianza spiegata PCA {pred['explained_variance_ratio']*100:.1f}%, RMSE a posteriori +/-{uncertainty_mm:.2f} mm)."
            if payload.lang == "it"
            else f"Generated via trained {tier_used} ({model_version}, {artifact.pair_count} UP/RP pairs, "
            f"PCA explained variance {pred['explained_variance_ratio']*100:.1f}%, posterior RMSE +/-{uncertainty_mm:.2f} mm)."
        )
    else:
        if payload.preferred_tier in ("tier1_pca_adm", "tier2_bayesian_ssm"):
            rationale.append(
                f"Nessun modello {payload.preferred_tier} addestrato trovato per {case.amputation_level.upper()}; "
                "ritorno automatico alle regole cliniche parametriche Tier 0."
                if payload.lang == "it"
                else f"No trained {payload.preferred_tier} model found for {case.amputation_level.upper()}; "
                "falling back cleanly to Tier 0 clinical parametric rules."
            )
        t0 = propose_tier0_params(meta, lang=payload.lang)
        tier_used = "tier0_rules"
        model_version = "clinical-rules-v1"
        zone_params = t0["zone_params"]
        alignment_params = t0["alignment_params"]
        trimline_params = t0["trimline_params"]
        rationale.extend(t0["rationale"])

    ai_mesh, _ = await run_in_threadpool(
        apply_rectification,
        canon_up,
        amputation_level=case.amputation_level,
        landmarks=landmarks,
        zone_params=zone_params,
        alignment_params=alignment_params,
        extra_vertex_disp_mm=residual_disp,
    )
    ai_asset = store_case_mesh(db, case, "ai_rp", ai_mesh)
    final_asset = store_case_mesh(db, case, "final_rp", ai_mesh)

    prev_rev = get_latest_revision(db, case_id)
    rev_num = (prev_rev.revision_number + 1) if prev_rev else 1
    delta_metrics = await run_in_threadpool(compute_delta_metrics, ai_mesh, ai_mesh, canon_up, case.amputation_level)

    rev = RectificationRevision(
        case_id=case.id,
        revision_number=rev_num,
        ai_tier_used=tier_used,
        model_version=model_version,
        zone_params_json=zone_params,
        ai_zone_params_json=zone_params,
        alignment_params_json=alignment_params,
        trimline_params_json=trimline_params,
        brush_strokes_json=[],
        ai_proposal_mesh_id=ai_asset.id,
        final_rp_mesh_id=final_asset.id,
        delta_metrics_json=delta_metrics,
        is_approved=False,
    )
    db.add(rev)
    case.status = "cad_ready"
    db.commit()
    db.refresh(rev)

    return {
        "revision": RectificationRevisionOut.model_validate(rev),
        "rationale": rationale,
        "uncertainty_rmse_mm": uncertainty_mm,
    }


@router.post("/api/troubleshoot")
def run_propositional_troubleshooting(payload: TroubleshootRequest):
    """Evaluate causal propositional rules for follow-up socket symptoms."""
    advice = diagnose_and_recommend(
        amputation_level=payload.amputation_level,
        symptoms=payload.symptoms,
        current_zone_params=payload.current_zone_params,
        lang=payload.lang,
    )
    return {"advice": advice}


@router.get("/api/datasets/summary")
def get_datasets_and_models_summary(db: Session = Depends(get_db)):
    """Return Section 06 dataset counts by level/source and all trained SSM model benchmarks."""
    counts_raw = (
        db.query(TrainingPair.amputation_level, TrainingPair.source_type, func.count(TrainingPair.id))
        .group_by(TrainingPair.amputation_level, TrainingPair.source_type)
        .all()
    )
    by_level = {"tt": {"synthetic": 0, "clinic_archive": 0, "live_delta": 0, "total": 0},
                "tf": {"synthetic": 0, "clinic_archive": 0, "live_delta": 0, "total": 0}}
    for lvl, src, cnt in counts_raw:
        if lvl in by_level:
            by_level[lvl][src] = int(cnt)
            by_level[lvl]["total"] += int(cnt)

    models = db.query(ModelArtifact).order_by(desc(ModelArtifact.id)).all()
    return {
        "counts": by_level,
        "benchmarks": {
            "manual_repeatability_95_mm": MANUAL_REPEATABILITY_95_MM,
            "mpt_repeatability_mm": MPT_REPEATABILITY_MM,
        },
        "models": [
            {
                "id": m.id,
                "amputation_level": m.amputation_level,
                "tier": m.tier,
                "version": m.version,
                "pair_count": m.pair_count,
                "n_components": m.n_components,
                "explained_variance_ratio": m.explained_variance_ratio,
                "cv_rmse_mm": m.cv_rmse_mm,
                "cv_p95_mm": m.cv_p95_mm,
                "mpt_p95_mm": m.mpt_p95_mm,
                "within_manual_repeatability": m.cv_p95_mm <= MANUAL_REPEATABILITY_95_MM,
                "within_mpt_repeatability": m.mpt_p95_mm <= MPT_REPEATABILITY_MM,
                "is_active": m.is_active,
                "created_at": m.created_at,
            }
            for m in models
        ],
    }


@router.post("/api/datasets/generate-synthetic")
async def generate_synthetic_dataset(payload: SyntheticDatasetRequest, db: Session = Depends(get_db)):
    """Section 06 Step 1: Generate synthetic UP/RP training pairs with exact mathematical ground truth."""
    existing = db.query(TrainingPair).filter(TrainingPair.amputation_level == payload.amputation_level).count()
    items = await run_in_threadpool(
        generate_synthetic_up_rp_pairs,
        amputation_level=payload.amputation_level,
        count=payload.count,
        seed=payload.seed,
        start_index=existing + 1,
    )
    for item in items:
        row = TrainingPair(
            amputation_level=item["amputation_level"],
            source_type=item["source_type"],
            pair_code=item["pair_code"],
            up_mesh_path=item["up_mesh_path"],
            rp_mesh_path=item["rp_mesh_path"],
            metadata_json=item["metadata"],
            scs_weight=item["scs_weight"],
        )
        db.add(row)
    db.commit()
    return {"generated": len(items), "amputation_level": payload.amputation_level}


def _parse_upload_mesh(filename: str, raw: bytes):
    suffix = Path(filename).suffix.lower()
    if suffix == ".stl":
        mesh = parse_stl_bytes(raw)
    elif suffix == ".obj":
        mesh = parse_obj_text(raw.decode("utf-8", errors="replace"))
    elif suffix == ".ply":
        mesh = parse_ply_bytes(raw)
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported pair mesh format: {suffix}")
    validate_mesh_budget(mesh)
    return mesh


def _process_clinic_archive_pair(
    up_name: str,
    up_bytes: bytes,
    rp_name: str,
    rp_bytes: bytes,
    amputation_level: Literal["tt", "tf"],
    side: Literal["L", "R"],
    up_path: Path,
    rp_path: Path,
):
    up_raw, _ = repair_mesh(_parse_upload_mesh(up_name, up_bytes))
    rp_raw, _ = repair_mesh(_parse_upload_mesh(rp_name, rp_bytes))

    lm = auto_estimate_landmarks(up_raw, amputation_level=amputation_level, side=side)
    canon_up, _, _ = register_to_canonical_grid(up_raw, lm, amputation_level=amputation_level, side=side)
    canon_rp, _, _ = register_to_canonical_grid(rp_raw, lm, amputation_level=amputation_level, side=side)
    save_mesh(canon_up, up_path)
    save_mesh(canon_rp, rp_path)


@router.post("/api/datasets/import-pair")
async def import_clinic_archive_pair(
    amputation_level: Literal["tt", "tf"] = Form(...),
    side: Literal["L", "R"] = Form("L"),
    pair_code: str = Form(...),
    etiology: str = Form("trauma"),
    soft_tissue_profile: str = Form("moderate"),
    scs_score: float = Form(8.5),
    up_file: UploadFile = File(...),
    rp_file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Section 06 Step 2: Import anonymized clinic archive UP + RP mesh pair & register onto canonical grid."""
    up_bytes = await read_upload_bounded(up_file)
    rp_bytes = await read_upload_bounded(rp_file)

    pair_dir = get_meshes_dir() / "training_pairs" / amputation_level / "clinic_archive"
    pair_dir.mkdir(parents=True, exist_ok=True)
    safe_code = "".join(c for c in pair_code if c.isalnum() or c in "-_") or "ARCHIVE"
    unique_code = f"ARC-{safe_code}-{db.query(TrainingPair).count() + 1:04d}"

    up_path = pair_dir / f"{unique_code}_UP.ply"
    rp_path = pair_dir / f"{unique_code}_RP.ply"
    await run_in_threadpool(
        _process_clinic_archive_pair,
        up_file.filename or "up.stl",
        up_bytes,
        rp_file.filename or "rp.stl",
        rp_bytes,
        amputation_level,
        side,
        up_path,
        rp_path,
    )

    row = TrainingPair(
        amputation_level=amputation_level,
        source_type="clinic_archive",
        pair_code=unique_code,
        up_mesh_path=str(up_path),
        rp_mesh_path=str(rp_path),
        metadata_json={
            "amputation_level": amputation_level,
            "etiology": etiology,
            "soft_tissue_profile": soft_tissue_profile,
        },
        scs_weight=max(0.5, min(1.2, scs_score / 8.5)),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"pair_code": row.pair_code, "amputation_level": row.amputation_level, "source_type": "clinic_archive"}


@router.post("/api/models/train")
async def train_model_endpoint(payload: TrainModelRequest, db: Session = Depends(get_db)):
    """Train Tier 1 (PCA + ADM) or Tier 2 (Bayesian SSM) on stored UP/RP canonical pairs."""
    pairs_rows = (
        db.query(TrainingPair)
        .filter(TrainingPair.amputation_level == payload.amputation_level)
        .order_by(TrainingPair.id)
        .all()
    )
    pair_dicts = [
        {
            "up_mesh_path": r.up_mesh_path,
            "rp_mesh_path": r.rp_mesh_path,
            "metadata": r.metadata_json,
            "scs_weight": r.scs_weight,
        }
        for r in pairs_rows
    ]
    try:
        result = await run_in_threadpool(
            train_ssm_model,
            pairs=pair_dicts,
            amputation_level=payload.amputation_level,
            tier=payload.tier,
            n_components=payload.n_components,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    db.query(ModelArtifact).filter(
        ModelArtifact.amputation_level == payload.amputation_level,
        ModelArtifact.tier == payload.tier,
    ).update({"is_active": False})

    artifact = ModelArtifact(
        amputation_level=payload.amputation_level,
        tier=payload.tier,
        version=result["version"],
        pair_count=result["pair_count"],
        n_components=result["n_components"],
        explained_variance_ratio=result["explained_variance_ratio"],
        cv_rmse_mm=result["cv_rmse_mm"],
        cv_p95_mm=result["cv_p95_mm"],
        mpt_p95_mm=result["mpt_p95_mm"],
        artifact_path=result["artifact_path"],
        is_active=True,
    )
    db.add(artifact)
    db.commit()
    db.refresh(artifact)
    return result
