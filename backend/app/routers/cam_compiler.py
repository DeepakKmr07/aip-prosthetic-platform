"""Layer 05 router: ISO 10328 CAM Compiler, offline slicing middleware, printer dispatch & Annex XIII."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.cam.printer_dispatch import dispatch_to_local_printer
from app.cam.slicer_service import detect_local_slicers, slice_build_offline
from app.config import get_exports_dir
from app.database import get_db
from app.geometry.mesh_io import load_mesh, save_mesh, serialize_3mf_bytes
from app.geometry.shell_compiler import compile_socket_shell, evaluate_iso10328_guardrails
from app.models import CamBuild
from app.regulatory.annex_xiii import generate_annex_xiii_dossier
from app.schemas import CamBuildOut, CamCompileRequest, PrinterDispatchRequest, SliceBuildRequest
from app.services import (
    assert_path_within_data_dir,
    case_to_meta_dict,
    get_case_or_404,
    get_latest_landmark_set,
    get_latest_mesh_asset,
    get_latest_revision,
    store_case_mesh,
)

router = APIRouter(tags=["Layer 5: Structural & CAM Compiler"])


@router.get("/api/cam/slicers")
def list_detected_local_slicers():
    """Report available offline CLI slicers (PrusaSlicer CLI, CuraEngine) on localhost."""
    return detect_local_slicers()


@router.post("/api/cases/{case_id}/cam/evaluate")
def evaluate_cam_preflight(case_id: int, payload: CamCompileRequest, db: Session = Depends(get_db)):
    """Dry-run ISO 10328 structural & clinical sign-off preflight validator."""
    case = get_case_or_404(db, case_id)
    lm_row = get_latest_landmark_set(db, case_id)
    landmarks_verified = bool(lm_row and lm_row.verified_by_clinician)
    return evaluate_iso10328_guardrails(
        material_id=payload.material_id,
        wall_thickness_mm=payload.wall_thickness_mm,
        distal_boss_enabled=payload.distal_boss_enabled,
        adjustable_panel_enabled=payload.adjustable_panel_enabled,
        panel_min_stop_mm=payload.panel_min_stop_mm,
        panel_max_stop_mm=payload.panel_max_stop_mm,
        clinician_signoff=payload.clinician_signoff,
        landmarks_verified=landmarks_verified,
        weight_kg=case.weight_kg,
        iso_p_class=case.iso_p_class,
        lang=payload.lang,
    )


def _compile_shell_and_exports_cpu(
    final_rp_path: str,
    trimline_params: dict[str, float],
    material_id: str,
    wall_thickness_mm: float,
    distal_boss_enabled: bool,
    adjustable_panel_enabled: bool,
    iso_p_class: str,
    side: str,
    stl_path: Path,
    threemf_path: Path,
    case_code: str,
    patient_ref: str,
    prescribing_clinician: str,
):
    final_rp = load_mesh(final_rp_path)
    compiled_mesh, shell_qa = compile_socket_shell(
        final_rp=final_rp,
        trimline_params=trimline_params,
        material_id=material_id,
        wall_thickness_mm=wall_thickness_mm,
        distal_boss_enabled=distal_boss_enabled,
        adjustable_panel_enabled=adjustable_panel_enabled,
        iso_p_class=iso_p_class,
        side=side,
    )
    if not shell_qa["is_watertight"]:
        return compiled_mesh, shell_qa

    save_mesh(compiled_mesh, stl_path)
    hw = shell_qa.get("hardware_interface", {})
    threemf_bytes = serialize_3mf_bytes(
        compiled_mesh,
        part_name=f"{case_code} Prosthetic Socket ({material_id})",
        metadata_extra={
            "PatientRef": patient_ref,
            "ISOPClass": iso_p_class,
            "WallThicknessMM": str(wall_thickness_mm),
            "DistalHardware": str(hw.get("bolt_pattern", "")),
            "ClinicianSignOff": prescribing_clinician,
        },
    )
    threemf_path.write_bytes(threemf_bytes)
    return compiled_mesh, shell_qa


@router.post("/api/cases/{case_id}/cam/compile", response_model=CamBuildOut)
async def compile_manufacturing_package(case_id: int, payload: CamCompileRequest, db: Session = Depends(get_db)):
    """Enforce ISO 10328 guardrails, compile watertight STL & 3MF shell, and write Annex XIII dossier."""
    case = get_case_or_404(db, case_id)
    rev = get_latest_revision(db, case_id)
    final_asset = get_latest_mesh_asset(db, case_id, "final_rp")
    lm_row = get_latest_landmark_set(db, case_id)
    if not rev or not final_asset:
        raise HTTPException(status_code=400, detail="Complete CAD rectification before CAM compilation.")

    landmarks_verified = bool(lm_row and lm_row.verified_by_clinician)
    guard = evaluate_iso10328_guardrails(
        material_id=payload.material_id,
        wall_thickness_mm=payload.wall_thickness_mm,
        distal_boss_enabled=payload.distal_boss_enabled,
        adjustable_panel_enabled=payload.adjustable_panel_enabled,
        panel_min_stop_mm=payload.panel_min_stop_mm,
        panel_max_stop_mm=payload.panel_max_stop_mm,
        clinician_signoff=payload.clinician_signoff,
        landmarks_verified=landmarks_verified,
        weight_kg=case.weight_kg,
        iso_p_class=case.iso_p_class,
        lang=payload.lang,
    )

    if not guard["passed"]:
        msg = (
            "Esportazione CAM bloccata dai controlli di sicurezza ISO 10328 / MDR."
            if payload.lang == "it"
            else "CAM export blocked by ISO 10328 / MDR guardrails."
        )
        raise HTTPException(
            status_code=422,
            detail={"message": msg, "issues": guard["issues"]},
        )

    exports_dir = get_exports_dir() / case.case_code
    exports_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    stl_path = exports_dir / f"{case.case_code}_socket_{payload.material_id}_{ts}.stl"
    threemf_path = exports_dir / f"{case.case_code}_socket_{payload.material_id}_{ts}.3mf"

    compiled_mesh, shell_qa = await run_in_threadpool(
        _compile_shell_and_exports_cpu,
        final_asset.file_path,
        rev.trimline_params_json,
        payload.material_id,
        payload.wall_thickness_mm,
        payload.distal_boss_enabled,
        payload.adjustable_panel_enabled,
        case.iso_p_class,
        case.side,
        stl_path,
        threemf_path,
        case.case_code,
        case.patient_ref,
        case.prescribing_clinician,
    )

    if not shell_qa["is_watertight"]:
        raise HTTPException(status_code=500, detail=f"Compiled socket failed watertightness check: {shell_qa}")

    store_case_mesh(db, case, "compiled_shell", compiled_mesh, extra_qa=shell_qa)

    build = CamBuild(
        case_id=case.id,
        revision_id=rev.id,
        material_id=payload.material_id,
        wall_thickness_mm=payload.wall_thickness_mm,
        distal_boss_enabled=payload.distal_boss_enabled,
        adjustable_panel_enabled=payload.adjustable_panel_enabled,
        panel_min_stop_mm=payload.panel_min_stop_mm,
        panel_max_stop_mm=payload.panel_max_stop_mm,
        clinician_signoff=payload.clinician_signoff,
        guardrail_passed=True,
        guardrail_issues_json=[],
        stl_path=str(stl_path),
        threemf_path=str(threemf_path),
    )

    rev_dict = {
        "ai_tier_used": rev.ai_tier_used,
        "model_version": rev.model_version,
        "revision_number": rev.revision_number,
        "approved_by": rev.approved_by,
        "zone_params_json": rev.zone_params_json,
        "alignment_params_json": rev.alignment_params_json,
        "trimline_params_json": rev.trimline_params_json,
        "delta_metrics_json": rev.delta_metrics_json,
    }
    cam_dict = {
        "material_id": build.material_id,
        "wall_thickness_mm": build.wall_thickness_mm,
        "distal_boss_enabled": build.distal_boss_enabled,
        "adjustable_panel_enabled": build.adjustable_panel_enabled,
        "panel_min_stop_mm": build.panel_min_stop_mm,
        "panel_max_stop_mm": build.panel_max_stop_mm,
        "guardrail_passed": build.guardrail_passed,
    }
    html_path, json_path = generate_annex_xiii_dossier(
        case_dict=case_to_meta_dict(case),
        revision_dict=rev_dict,
        cam_dict=cam_dict,
        landmark_metrics=lm_row.registration_metrics_json if lm_row else {},
        shell_qa=shell_qa,
        lang=payload.lang,
    )
    build.annex_xiii_path = str(html_path)
    build.dossier_json_path = str(json_path)

    rev.is_approved = True
    if not rev.approved_by:
        rev.approved_by = case.prescribing_clinician
    case.status = "cam_ready"

    db.add(build)
    db.commit()
    db.refresh(build)
    return build


@router.post("/api/cases/{case_id}/cam/builds/{build_id}/slice")
async def slice_cam_build_offline(
    case_id: int,
    build_id: int,
    payload: SliceBuildRequest,
    db: Session = Depends(get_db),
):
    """Generate locked ISO slicer profile (.ini) and execute PrusaSlicer/CuraEngine offline."""
    case = get_case_or_404(db, case_id)
    build = db.query(CamBuild).filter(CamBuild.id == build_id, CamBuild.case_id == case_id).first()
    if not build or not build.guardrail_passed:
        raise HTTPException(status_code=404, detail="Verified CAM build not found.")
    stl_path = Path(build.stl_path)
    if not stl_path.is_file():
        raise HTTPException(status_code=404, detail="Compiled STL mesh missing on disk.")

    res = await run_in_threadpool(
        slice_build_offline,
        stl_path=stl_path,
        case_code=case.case_code,
        build_id=build.id,
        material_id=build.material_id,
        wall_thickness_mm=build.wall_thickness_mm,
        iso_p_class=case.iso_p_class,
        preferred_engine=payload.preferred_engine,
        lang=payload.lang,
    )
    build.slicer_profile_path = res.get("slicer_profile_path", "")
    if res.get("gcode_path"):
        build.gcode_path = res["gcode_path"]
    db.commit()
    db.refresh(build)
    return res


@router.post("/api/cases/{case_id}/cam/builds/{build_id}/dispatch")
async def dispatch_cam_build_to_printer(
    case_id: int,
    build_id: int,
    payload: PrinterDispatchRequest,
    db: Session = Depends(get_db),
):
    """Enforce physical build-plate & material safety interlock before LAN printer/fab dispatch."""
    case = get_case_or_404(db, case_id)
    build = db.query(CamBuild).filter(CamBuild.id == build_id, CamBuild.case_id == case_id).first()
    if not build or not build.guardrail_passed:
        raise HTTPException(status_code=404, detail="Verified CAM build not found.")

    if not (
        payload.confirmed_build_plate_clear
        and payload.confirmed_material_verified
        and payload.confirmed_post_processing
    ):
        msg = (
            "Invio bloccato: confermare piatto libero, materiale ISO certificato e protocollo di post-lavorazione."
            if payload.lang == "it"
            else "Dispatch blocked: confirm build plate is clear, material is verified, and post-processing checklist is acknowledged."
        )
        raise HTTPException(status_code=422, detail=msg)

    rev = get_latest_revision(db, case_id)
    compiled_asset = get_latest_mesh_asset(db, case_id, "compiled_shell")
    shell_qa = compiled_asset.qa_report_json if compiled_asset else {}

    build_dict = {
        "id": build.id,
        "material_id": build.material_id,
        "wall_thickness_mm": build.wall_thickness_mm,
        "stl_path": build.stl_path,
        "threemf_path": build.threemf_path,
        "annex_xiii_path": build.annex_xiii_path,
        "dossier_json_path": build.dossier_json_path,
        "slicer_profile_path": build.slicer_profile_path,
        "gcode_path": build.gcode_path,
    }
    try:
        res = await run_in_threadpool(
            dispatch_to_local_printer,
            protocol=payload.protocol,
            build_dict=build_dict,
            case_dict=case_to_meta_dict(case),
            shell_qa=shell_qa,
            trimline_params=rev.trimline_params_json if rev else {},
            printer_url=payload.printer_url,
            api_key=payload.api_key,
            device_serial=payload.device_serial,
            start_immediately=payload.start_immediately,
            lang=payload.lang,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Local printer dispatch failed ({type(exc).__name__}). Verify local LAN connectivity.",
        ) from exc

    if res.get("artifact_path"):
        build.fab_bundle_path = str(res["artifact_path"])
    build.dispatch_log_json = {
        "protocol": res.get("protocol"),
        "status": res.get("status"),
        "target_host": res.get("target_host", ""),
        "started": bool(res.get("started", False)),
        "dispatched_utc": datetime.now(timezone.utc).isoformat(),
    }
    db.commit()
    db.refresh(build)
    return res


@router.get("/api/cases/{case_id}/cam/builds/{build_id}/download/{artifact}")
def download_cam_artifact(case_id: int, build_id: int, artifact: str, db: Session = Depends(get_db)):
    """Download compiled STL, 3MF, G-code, locked .ini profile, Central Fab ZIP, or Annex XIII dossier."""
    get_case_or_404(db, case_id)
    build = db.query(CamBuild).filter(CamBuild.id == build_id, CamBuild.case_id == case_id).first()
    if not build:
        raise HTTPException(status_code=404, detail="CAM build not found.")

    path_map = {
        "stl": (build.stl_path, "application/octet-stream"),
        "threemf": (build.threemf_path, "application/vnd.ms-package.3dmanufacturing-3dmodel"),
        "annex_xiii": (build.annex_xiii_path, "text/html"),
        "dossier_json": (build.dossier_json_path, "application/json"),
        "slicer_ini": (build.slicer_profile_path, "text/plain"),
        "gcode": (build.gcode_path, "text/plain"),
        "central_fab_zip": (build.fab_bundle_path, "application/zip"),
        "bambu_3mf": (build.fab_bundle_path, "application/vnd.ms-package.3dmanufacturing-3dmodel"),
    }
    if artifact not in path_map:
        raise HTTPException(status_code=400, detail="Invalid artifact type.")
    target_path, media = path_map[artifact]
    if not target_path:
        raise HTTPException(status_code=404, detail="Artifact file not found on disk.")
    safe_path = assert_path_within_data_dir(target_path)
    if not safe_path.exists():
        raise HTTPException(status_code=404, detail="Artifact file not found on disk.")
    disposition = "inline" if artifact in ("annex_xiii", "dossier_json", "slicer_ini") else "attachment"
    return FileResponse(
        path=str(safe_path),
        filename=safe_path.name,
        media_type=media,
        content_disposition_type=disposition,
    )
