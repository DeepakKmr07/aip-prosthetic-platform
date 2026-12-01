"""Layer 01 router: Case management, 3D scan upload/repair, sample limb generation, and mesh payloads."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.geometry.mesh_io import load_mesh, mesh_to_json_payload, parse_aop_text, parse_obj_text, parse_ply_bytes, parse_stl_bytes
from app.geometry.mesh_repair import repair_mesh
from app.geometry.sample_limbs import generate_sample_limb
from app.models import ClinicianUser, PatientCase
from app.schemas import CaseCreate, CaseDetailOut, CaseUpdate, MeshAssetOut, PatientCaseOut, SampleLimbRequest
from app.services import (
    assert_path_within_data_dir,
    cleanup_orphan_mesh_files,
    compute_iso_p_class,
    compute_scalar_diff_mm,
    delete_case_and_artifacts,
    get_case_or_404,
    get_latest_mesh_asset,
    store_case_mesh,
)
from app.upload_guard import read_upload_bounded, validate_mesh_budget

router = APIRouter(prefix="/api/cases", tags=["Layer 1: Ingestion & Case Store"])


@router.get("", response_model=list[PatientCaseOut])
def list_cases(db: Session = Depends(get_db)):
    return db.query(PatientCase).order_by(desc(PatientCase.updated_at), desc(PatientCase.id)).all()


@router.post("", response_model=PatientCaseOut, status_code=201)
def create_case(
    payload: CaseCreate,
    db: Session = Depends(get_db),
    current_user: ClinicianUser = Depends(get_current_user),
):
    count = db.query(PatientCase).count() + 1
    case_code = f"AIP-{datetime.now(timezone.utc).year}-{count:03d}"
    while db.query(PatientCase).filter(PatientCase.case_code == case_code).first():
        count += 1
        case_code = f"AIP-{datetime.now(timezone.utc).year}-{count:03d}"

    clinician_name = payload.prescribing_clinician
    if clinician_name == "Dr. M. Rossi" and current_user.full_name:
        clinician_name = current_user.full_name
    tecnico_id = payload.tecnico_ortopedico_id
    if tecnico_id == "TO-IT-04819" and current_user.signing_id:
        tecnico_id = current_user.signing_id

    case = PatientCase(
        case_code=case_code,
        patient_ref=payload.patient_ref,
        amputation_level=payload.amputation_level,
        side=payload.side,
        age=payload.age,
        sex=payload.sex,
        etiology=payload.etiology,
        time_since_amputation_months=payload.time_since_amputation_months,
        weight_kg=payload.weight_kg,
        activity_k_level=payload.activity_k_level,
        iso_p_class=compute_iso_p_class(payload.weight_kg),
        liner_type=payload.liner_type,
        liner_thickness_mm=payload.liner_thickness_mm,
        suspension_type=payload.suspension_type,
        soft_tissue_profile=payload.soft_tissue_profile,
        scanner_profile=payload.scanner_profile,
        prescribing_clinician=clinician_name,
        tecnico_ortopedico_id=tecnico_id,
        notes=payload.notes,
        status="intake",
        created_by_user_id=current_user.id if current_user.id > 0 else None,
    )
    db.add(case)
    db.commit()
    db.refresh(case)
    return case


@router.post("/maintenance/cleanup-orphans")
def run_orphan_mesh_cleanup(db: Session = Depends(get_db)):
    """Remove unreferenced mesh/export/slicer files and legacy pickle model artifacts."""
    return cleanup_orphan_mesh_files(db)


@router.get("/{case_id}", response_model=CaseDetailOut)
def get_case_detail(case_id: int, db: Session = Depends(get_db)):
    return get_case_or_404(db, case_id)


@router.delete("/{case_id}")
def delete_case_gdpr(case_id: int, db: Session = Depends(get_db)):
    """GDPR Art. 17 right-to-erasure: permanently delete a case and all stored 3D/export files."""
    case = get_case_or_404(db, case_id)
    return delete_case_and_artifacts(db, case)


@router.patch("/{case_id}", response_model=PatientCaseOut)
def update_case(case_id: int, payload: CaseUpdate, db: Session = Depends(get_db)):
    case = get_case_or_404(db, case_id)
    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(case, k, v)
    if "weight_kg" in data:
        case.iso_p_class = compute_iso_p_class(case.weight_kg)
    db.commit()
    db.refresh(case)
    return case


def _parse_and_optionally_repair_scan(raw_bytes: bytes, suffix: str, auto_repair: bool):
    if suffix == ".stl":
        mesh = parse_stl_bytes(raw_bytes)
    elif suffix == ".obj":
        mesh = parse_obj_text(raw_bytes.decode("utf-8", errors="replace"))
    elif suffix == ".ply":
        mesh = parse_ply_bytes(raw_bytes)
    elif suffix == ".aop":
        mesh = parse_aop_text(raw_bytes.decode("utf-8", errors="replace"))
    else:
        raise ValueError(f"UNSUPPORTED_FORMAT:{suffix}")

    validate_mesh_budget(mesh)
    repair_info: dict = {}
    if auto_repair:
        mesh, repair_info = repair_mesh(mesh, auto_scale_meters=True, cap_holes=True)
    return mesh, repair_info


@router.post("/{case_id}/upload-scan", response_model=MeshAssetOut)
async def upload_raw_scan(
    case_id: int,
    file: UploadFile = File(...),
    auto_repair: bool = Query(True),
    db: Session = Depends(get_db),
):
    case = get_case_or_404(db, case_id)
    suffix = Path(file.filename or "scan.stl").suffix.lower()
    if suffix not in (".stl", ".obj", ".ply", ".aop"):
        raise HTTPException(status_code=400, detail=f"Unsupported mesh format '{suffix}'. Use .stl, .obj, .ply, or .aop.")

    raw_bytes = await read_upload_bounded(file)

    try:
        mesh, repair_info = await run_in_threadpool(_parse_and_optionally_repair_scan, raw_bytes, suffix, auto_repair)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to parse 3D mesh: {exc}") from exc

    asset = store_case_mesh(
        db,
        case,
        "raw_up",
        mesh,
        extra_qa={"uploaded_filename": file.filename, "repair_actions": repair_info.get("repair_actions", [])},
    )
    case.status = "scan_ingested"
    db.commit()
    db.refresh(asset)
    return asset


@router.post("/{case_id}/generate-sample-scan", response_model=MeshAssetOut)
async def generate_case_sample_scan(
    case_id: int,
    payload: SampleLimbRequest,
    db: Session = Depends(get_db),
):
    case = get_case_or_404(db, case_id)
    mesh = await run_in_threadpool(
        generate_sample_limb,
        amputation_level=case.amputation_level,
        side=case.side,
        seed=payload.seed,
        circumference_scale=payload.circumference_scale,
        length_mm=payload.length_mm,
    )
    asset = store_case_mesh(db, case, "raw_up", mesh, extra_qa={"generated_seed": payload.seed})
    case.status = "scan_ingested"
    db.commit()
    db.refresh(asset)
    return asset


@router.get("/{case_id}/meshes/{role}/json")
def get_mesh_render_json(
    case_id: int,
    role: str,
    heatmap_vs: str | None = Query(None, description="Optional base mesh role for mm heatmap (e.g., canonical_up or ai_rp)"),
    db: Session = Depends(get_db),
):
    get_case_or_404(db, case_id)
    asset = get_latest_mesh_asset(db, case_id, role)
    if not asset:
        raise HTTPException(status_code=404, detail=f"No mesh stored for role '{role}'")
    mesh_path = assert_path_within_data_dir(asset.file_path)
    mesh = load_mesh(mesh_path)

    scalars = None
    if heatmap_vs:
        base_asset = get_latest_mesh_asset(db, case_id, heatmap_vs)
        if base_asset:
            base_mesh = load_mesh(assert_path_within_data_dir(base_asset.file_path))
            scalars = compute_scalar_diff_mm(base_mesh, mesh)

    payload = mesh_to_json_payload(mesh, scalars_mm=scalars)
    payload["role"] = role
    payload["asset_id"] = asset.id
    payload["qa"] = asset.qa_report_json
    return payload


@router.get("/{case_id}/meshes/{role}/download")
def download_case_mesh(case_id: int, role: str, db: Session = Depends(get_db)):
    case = get_case_or_404(db, case_id)
    asset = get_latest_mesh_asset(db, case_id, role)
    if not asset:
        raise HTTPException(status_code=404, detail=f"Mesh '{role}' not available")
    safe_path = assert_path_within_data_dir(asset.file_path)
    if not safe_path.exists():
        raise HTTPException(status_code=404, detail=f"Mesh '{role}' not available")
    return FileResponse(
        path=str(safe_path),
        filename=f"{case.case_code}_{role}.{asset.file_format}",
        media_type="application/octet-stream",
    )
