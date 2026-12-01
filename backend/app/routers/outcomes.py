"""Layer 06 router: Follow-up PMCF outcomes, longitudinal volume drift, and active learning loop."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.config import PERIMETER_MDC_PCT, get_meshes_dir
from app.database import get_db
from app.geometry.landmarks import auto_estimate_landmarks
from app.geometry.mesh_io import load_mesh, parse_obj_text, parse_ply_bytes, parse_stl_bytes, save_mesh
from app.geometry.mesh_repair import compute_slice_profile, inspect_mesh, repair_mesh
from app.geometry.registration import icp_rigid_align, register_to_canonical_grid
from app.geometry.rectification import compute_ring_perimeters, unalign_vertices
from app.ml.rules_engine import diagnose_and_recommend
from app.models import FollowUpVisit, TrainingPair
from app.schemas import FollowUpVisitOut
from app.services import (
    case_to_meta_dict,
    get_case_or_404,
    get_latest_mesh_asset,
    get_latest_revision,
    store_case_mesh,
)
from app.upload_guard import read_upload_bounded, validate_mesh_budget

router = APIRouter(prefix="/api/cases", tags=["Layer 6: Outcome & Active Learning"])


def _process_followup_scan_cpu(
    raw_bytes: bytes,
    suffix: str,
    amputation_level: str,
    side: str,
    base_file_path: str | None,
):
    if suffix == ".stl":
        f_mesh = parse_stl_bytes(raw_bytes)
    elif suffix == ".obj":
        f_mesh = parse_obj_text(raw_bytes.decode("utf-8", errors="replace"))
    elif suffix == ".ply":
        f_mesh = parse_ply_bytes(raw_bytes)
    else:
        raise ValueError(f"Unsupported follow-up scan format: {suffix}")

    validate_mesh_budget(f_mesh)
    f_mesh, _ = repair_mesh(f_mesh, auto_scale_meters=True, cap_holes=True)
    lm = auto_estimate_landmarks(f_mesh, amputation_level=amputation_level, side=side)
    canon_follow, _, _ = register_to_canonical_grid(f_mesh, lm, amputation_level=amputation_level, side=side)

    volume_drift_pct = None
    max_perim_drift_pct = None
    mdc_exceeded = False
    if base_file_path:
        canon_base = load_mesh(base_file_path)
        aligned_verts, _, _ = icp_rigid_align(canon_follow.vertices, canon_base.vertices, max_iter=10)
        canon_follow_aligned = canon_follow.copy()
        canon_follow_aligned.vertices = aligned_verts

        p_base = compute_ring_perimeters(canon_base)
        p_follow = compute_ring_perimeters(canon_follow_aligned)
        if len(p_base) > 0 and len(p_follow) > 0:
            pct_rings = 100.0 * (p_follow - p_base) / np.maximum(p_base, 1e-6)
            vol_drift = float(np.mean(100.0 * ((p_follow[4:24] / np.maximum(p_base[4:24], 1e-6)) ** 2 - 1.0)))
            max_p_drift = float(np.max(np.abs(pct_rings[4:24])))
            volume_drift_pct = round(vol_drift, 2)
            max_perim_drift_pct = round(max_p_drift, 2)
            mdc_exceeded = max_p_drift >= PERIMETER_MDC_PCT

    return canon_follow, volume_drift_pct, max_perim_drift_pct, mdc_exceeded


@router.post("/{case_id}/followups", response_model=FollowUpVisitOut)
async def log_followup_visit(
    case_id: int,
    socket_stage: str = Form("check_socket"),
    scs_score: float = Form(8.5),
    peq_score: float = Form(78.0),
    daily_wear_hours: float = Form(9.0),
    steps_per_day: int = Form(4000),
    symptoms_json: str = Form("[]"),
    notes: str = Form(""),
    lang: str = Form("en"),
    scan_file: UploadFile | None = File(None),
    db: Session = Depends(get_db),
):
    """Log SCS/PEQ clinical outcome, run propositional diagnostics, and compute longitudinal volume drift."""
    case = get_case_or_404(db, case_id)
    try:
        symptoms = json.loads(symptoms_json)
        if not isinstance(symptoms, list):
            symptoms = []
    except Exception:
        symptoms = []

    rev = get_latest_revision(db, case_id)
    current_zones = rev.zone_params_json if rev else {}

    followup_mesh_id = None
    volume_drift_pct = None
    max_perim_drift_pct = None
    mdc_exceeded = False

    if scan_file is not None and scan_file.filename:
        suffix = Path(scan_file.filename).suffix.lower()
        if suffix not in (".stl", ".obj", ".ply"):
            raise HTTPException(status_code=400, detail=f"Unsupported follow-up scan format: {suffix}")
        raw_bytes = await read_upload_bounded(scan_file)
        base_asset = get_latest_mesh_asset(db, case_id, "canonical_up")
        base_path = base_asset.file_path if base_asset else None
        canon_follow, volume_drift_pct, max_perim_drift_pct, mdc_exceeded = await run_in_threadpool(
            _process_followup_scan_cpu,
            raw_bytes,
            suffix,
            case.amputation_level,
            case.side,
            base_path,
        )
        asset = store_case_mesh(db, case, "followup_scan", canon_follow)
        followup_mesh_id = asset.id
        if mdc_exceeded and "volume_atrophy_drift" not in symptoms:
            symptoms.append("volume_atrophy_drift")

    advice = diagnose_and_recommend(
        amputation_level=case.amputation_level,
        symptoms=symptoms,
        current_zone_params=current_zones,
        lang=lang,
    )

    visit_num = db.query(FollowUpVisit).filter(FollowUpVisit.case_id == case_id).count() + 1
    visit = FollowUpVisit(
        case_id=case.id,
        visit_number=visit_num,
        socket_stage=socket_stage,
        scs_score=scs_score,
        peq_score=peq_score,
        daily_wear_hours=daily_wear_hours,
        steps_per_day=steps_per_day,
        symptoms_json=symptoms,
        notes=notes,
        followup_mesh_id=followup_mesh_id,
        volume_drift_pct=volume_drift_pct,
        max_perimeter_drift_pct=max_perim_drift_pct,
        mdc_exceeded=mdc_exceeded,
        troubleshooting_advice_json=advice,
    )
    db.add(visit)
    db.commit()
    db.refresh(visit)
    return visit


@router.post("/{case_id}/promote-to-training")
def promote_case_to_active_learning(case_id: int, scs_score: float = 8.8, db: Session = Depends(get_db)):
    """Promote validated case (Canonical UP + Final RP + clinician delta) into active-learning corpus."""
    case = get_case_or_404(db, case_id)
    up_asset = get_latest_mesh_asset(db, case_id, "canonical_up")
    final_asset = get_latest_mesh_asset(db, case_id, "final_rp")
    rev = get_latest_revision(db, case_id)
    if not up_asset or not final_asset or not rev:
        raise HTTPException(status_code=400, detail="Case must have canonical_up and final_rp meshes.")

    pair_code = f"LIVE-{case.case_code}-R{rev.revision_number}"
    existing = db.query(TrainingPair).filter(TrainingPair.pair_code == pair_code).first()
    if existing:
        return {"pair_code": pair_code, "status": "already_promoted"}

    meta = case_to_meta_dict(case)
    meta["zone_params"] = rev.zone_params_json
    meta["delta_metrics"] = rev.delta_metrics_json

    out_dir = get_meshes_dir() / "training_pairs" / case.amputation_level / "live_delta"
    out_dir.mkdir(parents=True, exist_ok=True)
    up_dst = out_dir / f"{pair_code}_UP.ply"
    rp_dst = out_dir / f"{pair_code}_RP.ply"
    up_mesh = load_mesh(up_asset.file_path)
    rp_mesh = load_mesh(final_asset.file_path)
    if rp_mesh.metadata.get("alignment_params"):
        rp_mesh.vertices = unalign_vertices(rp_mesh.vertices, rp_mesh.metadata.get("alignment_params"))
    save_mesh(up_mesh, up_dst)
    save_mesh(rp_mesh, rp_dst)

    row = TrainingPair(
        amputation_level=case.amputation_level,
        source_type="live_delta",
        pair_code=pair_code,
        up_mesh_path=str(up_dst),
        rp_mesh_path=str(rp_dst),
        metadata_json=meta,
        scs_weight=round(max(0.5, min(1.3, scs_score / 8.5)), 2),
    )
    db.add(row)
    db.commit()
    return {"pair_code": pair_code, "status": "promoted", "amputation_level": case.amputation_level}
