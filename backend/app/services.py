"""Shared database, mesh storage, and demo seeding helpers for AiP routers."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import numpy as np
from fastapi import HTTPException
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.config import get_data_dir, get_exports_dir, get_meshes_dir, get_models_dir, get_slicer_dir
from app.geometry.landmarks import auto_estimate_landmarks
from app.geometry.mesh_io import MeshData, load_mesh, save_mesh
from app.geometry.mesh_repair import compute_slice_profile, inspect_mesh
from app.geometry.rectification import (
    apply_rectification,
    compute_delta_metrics,
    get_default_alignment,
    get_default_trimline,
    get_zone_specs,
    unalign_vertices,
)
from app.geometry.registration import register_to_canonical_grid
from app.geometry.sample_limbs import generate_sample_limb
from app.ml.rules_engine import propose_tier0_params
from app.models import CamBuild, LandmarkSet, MeshAsset, ModelArtifact, PatientCase, RectificationRevision, TrainingPair


def compute_iso_p_class(weight_kg: float) -> str:
    if weight_kg <= 60.0:
        return "P3"
    if weight_kg <= 80.0:
        return "P4"
    if weight_kg <= 100.0:
        return "P5"
    return "P6"


def get_case_or_404(db: Session, case_id: int) -> PatientCase:
    case = db.query(PatientCase).filter(PatientCase.id == case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail=f"Case {case_id} not found")
    return case


def get_latest_mesh_asset(db: Session, case_id: int, role: str) -> MeshAsset | None:
    return (
        db.query(MeshAsset)
        .filter(MeshAsset.case_id == case_id, MeshAsset.role == role)
        .order_by(desc(MeshAsset.id))
        .first()
    )


def get_latest_landmark_set(db: Session, case_id: int) -> LandmarkSet | None:
    return (
        db.query(LandmarkSet)
        .filter(LandmarkSet.case_id == case_id)
        .order_by(desc(LandmarkSet.id))
        .first()
    )


def get_latest_revision(db: Session, case_id: int) -> RectificationRevision | None:
    return (
        db.query(RectificationRevision)
        .filter(RectificationRevision.case_id == case_id)
        .order_by(desc(RectificationRevision.revision_number), desc(RectificationRevision.id))
        .first()
    )


def store_case_mesh(
    db: Session,
    case: PatientCase,
    role: str,
    mesh: MeshData,
    file_ext: str | None = None,
    extra_qa: dict[str, Any] | None = None,
) -> MeshAsset:
    """Persist mesh on disk and create a MeshAsset record.

    Canonical indexed meshes use ASCII PLY so exact vertex index order (0..3360) and metadata are preserved.
    """
    if file_ext is None:
        file_ext = "ply" if role in ("canonical_up", "ai_rp", "final_rp", "followup_scan") else "stl"
    case_dir = get_meshes_dir() / case.case_code
    case_dir.mkdir(parents=True, exist_ok=True)
    existing_cnt = db.query(MeshAsset).filter(MeshAsset.case_id == case.id, MeshAsset.role == role).count()
    file_path = case_dir / f"{role}_v{existing_cnt + 1}.{file_ext}"
    save_mesh(mesh, file_path)

    qa = inspect_mesh(mesh)
    if extra_qa:
        qa.update(extra_qa)
    if role in ("raw_up", "canonical_up", "final_rp", "followup_scan"):
        qa["slice_profile"] = compute_slice_profile(mesh, n_slices=10)

    asset = MeshAsset(
        case_id=case.id,
        role=role,
        file_path=str(file_path),
        file_format=file_ext,
        vertex_count=qa["vertex_count"],
        face_count=qa["face_count"],
        is_watertight=qa["is_watertight"],
        volume_ml=qa["volume_ml"],
        bbox_json=qa["bbox"],
        qa_report_json=qa,
    )
    db.add(asset)
    db.flush()
    return asset


def case_to_meta_dict(case: PatientCase) -> dict[str, Any]:
    return {
        "id": case.id,
        "case_code": case.case_code,
        "patient_ref": case.patient_ref,
        "amputation_level": case.amputation_level,
        "side": case.side,
        "age": case.age,
        "sex": case.sex,
        "etiology": case.etiology,
        "time_since_amputation_months": case.time_since_amputation_months,
        "weight_kg": case.weight_kg,
        "activity_k_level": case.activity_k_level,
        "iso_p_class": case.iso_p_class,
        "liner_type": case.liner_type,
        "liner_thickness_mm": case.liner_thickness_mm,
        "suspension_type": case.suspension_type,
        "soft_tissue_profile": case.soft_tissue_profile,
        "scanner_profile": case.scanner_profile,
        "prescribing_clinician": case.prescribing_clinician,
        "tecnico_ortopedico_id": case.tecnico_ortopedico_id,
    }


def compute_scalar_diff_mm(base_mesh: MeshData, target_mesh: MeshData) -> np.ndarray | None:
    """Compute signed outward normal displacement between matching-topology canonical meshes."""
    if len(base_mesh.vertices) != len(target_mesh.vertices):
        return None
    base_v = unalign_vertices(base_mesh.vertices, base_mesh.metadata.get("alignment_params"))
    target_v = unalign_vertices(target_mesh.vertices, target_mesh.metadata.get("alignment_params"))
    diff = target_v - base_v
    r_xy = np.hypot(base_v[:, 0], base_v[:, 1])
    radial = np.zeros_like(base_v)
    nz = r_xy > 1e-4
    radial[nz, 0] = base_v[nz, 0] / r_xy[nz]
    radial[nz, 1] = base_v[nz, 1] / r_xy[nz]
    radial[~nz, 2] = -1.0
    return np.einsum("ij,ij->i", diff, radial)


def seed_initial_clinic_cases(db: Session) -> None:
    """Seed two ready-to-inspect clinical pilot cases (1 TT + 1 TF) when database is empty."""
    if db.query(PatientCase).count() > 0:
        return

    seeds = [
        {
            "case_code": "AIP-2026-001",
            "patient_ref": "VEN-PT-104",
            "amputation_level": "tt",
            "side": "L",
            "age": 52,
            "sex": "M",
            "etiology": "trauma",
            "time_since_amputation_months": 24,
            "weight_kg": 79.0,
            "activity_k_level": "K3",
            "liner_type": "Silicone Locking/Cushion",
            "liner_thickness_mm": 3.0,
            "suspension_type": "suction",
            "soft_tissue_profile": "moderate",
            "scanner_profile": "Shining 3D EinScan Pro",
            "prescribing_clinician": "Dr. L. Bianchi",
            "tecnico_ortopedico_id": "TO-VEN-02914",
            "notes": "Pilot transtibial check-socket intake. Mild lateral fibular head prominence; check PT bar relief balance.",
            "seed_geom": 42,
        },
        {
            "case_code": "AIP-2026-002",
            "patient_ref": "VEN-TF-209",
            "amputation_level": "tf",
            "side": "R",
            "age": 64,
            "sex": "F",
            "etiology": "vascular",
            "time_since_amputation_months": 11,
            "weight_kg": 68.0,
            "activity_k_level": "K2",
            "liner_type": "Gel Liner",
            "liner_thickness_mm": 6.0,
            "suspension_type": "vacuum",
            "soft_tissue_profile": "compliant",
            "scanner_profile": "Structure Sensor Pro",
            "prescribing_clinician": "Dr. M. Rossi",
            "tecnico_ortopedico_id": "TO-VEN-02914",
            "notes": "Right transfemoral Ischial Containment pilot case; monitor Scarpa's triangle compression.",
            "seed_geom": 77,
        },
    ]

    for s in seeds:
        geom_seed = s.pop("seed_geom")
        case = PatientCase(**s, iso_p_class=compute_iso_p_class(s["weight_kg"]), status="cad_ready")
        db.add(case)
        db.flush()

        raw_mesh = generate_sample_limb(amputation_level=case.amputation_level, side=case.side, seed=geom_seed)
        store_case_mesh(db, case, "raw_up", raw_mesh)

        lm = auto_estimate_landmarks(raw_mesh, amputation_level=case.amputation_level, side=case.side)
        canon_up, canon_lm, reg_metrics = register_to_canonical_grid(
            raw_mesh, lm, amputation_level=case.amputation_level, side=case.side
        )
        store_case_mesh(db, case, "canonical_up", canon_up)

        lm_row = LandmarkSet(
            case_id=case.id,
            source="auto",
            landmarks_json=canon_lm,
            registration_metrics_json=reg_metrics,
            verified_by_clinician=True,
        )
        db.add(lm_row)

        proposal = propose_tier0_params(case_to_meta_dict(case))
        ai_mesh, _ = apply_rectification(
            canon_up,
            amputation_level=case.amputation_level,
            landmarks=canon_lm,
            zone_params=proposal["zone_params"],
            alignment_params=proposal["alignment_params"],
        )
        ai_asset = store_case_mesh(db, case, "ai_rp", ai_mesh)
        final_asset = store_case_mesh(db, case, "final_rp", ai_mesh)

        delta_metrics = compute_delta_metrics(ai_mesh, ai_mesh, canon_up, case.amputation_level)
        rev = RectificationRevision(
            case_id=case.id,
            revision_number=1,
            ai_tier_used="tier0_rules",
            model_version="clinical-rules-v1",
            zone_params_json=proposal["zone_params"],
            ai_zone_params_json=proposal["zone_params"],
            alignment_params_json=proposal["alignment_params"],
            trimline_params_json=proposal["trimline_params"],
            brush_strokes_json=[],
            ai_proposal_mesh_id=ai_asset.id,
            final_rp_mesh_id=final_asset.id,
            delta_metrics_json=delta_metrics,
            is_approved=False,
        )
        db.add(rev)

    db.commit()


def assert_path_within_data_dir(target_path: str | Path) -> Path:
    """Resolve and verify a stored file path resides strictly inside get_data_dir()."""
    data_root = get_data_dir().resolve()
    resolved = Path(target_path).resolve()
    if resolved != data_root and data_root not in resolved.parents:
        raise HTTPException(status_code=403, detail="Access denied: file path lies outside workspace storage.")
    return resolved


def _safe_unlink_within_data(path_str: str | None) -> bool:
    if not path_str:
        return False
    p = Path(path_str)
    data_root = get_data_dir().resolve()
    try:
        resolved = p.resolve()
    except OSError:
        return False
    if data_root not in resolved.parents:
        return False
    if resolved.is_file():
        resolved.unlink(missing_ok=True)
        return True
    return False


def delete_case_and_artifacts(db: Session, case: PatientCase) -> dict[str, Any]:
    """GDPR Art. 17 right-to-erasure: cascade delete DB records and scrub case mesh/export files."""
    case_id = case.id
    case_code = case.case_code
    file_candidates: set[str] = {m.file_path for m in case.meshes if m.file_path}
    for build in case.cam_builds:
        for attr in (
            "stl_path",
            "threemf_path",
            "annex_xiii_path",
            "dossier_json_path",
            "gcode_path",
            "slicer_profile_path",
            "fab_bundle_path",
        ):
            val = getattr(build, attr, "")
            if val:
                file_candidates.add(val)

    db.delete(case)
    db.commit()

    removed = 0
    for fpath in file_candidates:
        if _safe_unlink_within_data(fpath):
            removed += 1

    for base_dir in (get_meshes_dir(), get_exports_dir(), get_slicer_dir()):
        case_dir = base_dir / case_code
        if case_dir.exists() and case_dir.is_dir():
            for child in case_dir.rglob("*"):
                if child.is_file():
                    removed += 1
            shutil.rmtree(case_dir, ignore_errors=True)

    return {"deleted_case_id": case_id, "case_code": case_code, "files_removed": removed}


def cleanup_orphan_mesh_files(db: Session) -> dict[str, Any]:
    """Remove unreferenced files under data/meshes, data/exports, data/slicer, and legacy .pkl models."""
    referenced: set[Path] = set()
    for (fp,) in db.query(MeshAsset.file_path).all():
        if fp:
            referenced.add(Path(fp).resolve())
    for up_fp, rp_fp in db.query(TrainingPair.up_mesh_path, TrainingPair.rp_mesh_path).all():
        if up_fp:
            referenced.add(Path(up_fp).resolve())
        if rp_fp:
            referenced.add(Path(rp_fp).resolve())
    for build in db.query(CamBuild).all():
        for attr in (
            "stl_path",
            "threemf_path",
            "annex_xiii_path",
            "dossier_json_path",
            "gcode_path",
            "slicer_profile_path",
            "fab_bundle_path",
        ):
            val = getattr(build, attr, "")
            if val:
                referenced.add(Path(val).resolve())

    # Remove legacy .pkl rows/artifacts for SEC-03 compliance
    legacy_models_removed = 0
    for m in db.query(ModelArtifact).all():
        p = Path(m.artifact_path)
        if p.suffix.lower() == ".pkl" or not p.exists():
            if p.suffix.lower() == ".pkl" and p.exists():
                p.unlink(missing_ok=True)
            db.delete(m)
            legacy_models_removed += 1
    if legacy_models_removed:
        db.commit()

    models_dir = get_models_dir()
    for pkl in models_dir.glob("*.pkl"):
        pkl.unlink(missing_ok=True)
        legacy_models_removed += 1

    removed_files = 0
    freed_bytes = 0
    for root_dir in (get_meshes_dir(), get_exports_dir(), get_slicer_dir()):
        if not root_dir.exists():
            continue
        for f in list(root_dir.rglob("*")):
            if f.is_file() and f.resolve() not in referenced:
                try:
                    sz = f.stat().st_size
                    f.unlink(missing_ok=True)
                    removed_files += 1
                    freed_bytes += sz
                except OSError:
                    pass
        # Remove empty directories bottom-up
        for d in sorted((p for p in root_dir.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
            try:
                if not any(d.iterdir()):
                    d.rmdir()
            except OSError:
                pass

    return {
        "orphan_files_removed": removed_files,
        "freed_bytes": freed_bytes,
        "legacy_pickle_models_removed": legacy_models_removed,
    }
