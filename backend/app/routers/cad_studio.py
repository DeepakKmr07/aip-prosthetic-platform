"""Layer 04 router: Parametric CAD Studio, interactive brush/zone edits, trimline spline, and delta log."""

from __future__ import annotations

import numpy as np
from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.config import CANONICAL_N_THETA, CANONICAL_N_Z
from app.database import get_db
from app.geometry.mesh_io import load_mesh, save_mesh
from app.geometry.rectification import (
    apply_alignment_to_verts,
    apply_rectification,
    compute_delta_metrics,
    compute_ring_perimeters,
    evaluate_trimline_heights,
    unalign_vertices,
)
from app.models import ClinicianUser, RectificationRevision
from app.schemas import CadUpdateRequest, RectificationRevisionOut
from app.services import (
    get_case_or_404,
    get_latest_landmark_set,
    get_latest_mesh_asset,
    get_latest_revision,
    store_case_mesh,
)

router = APIRouter(prefix="/api/cases", tags=["Layer 4: Parametric CAD Studio"])


def _apply_cad_update_cpu(
    canon_path: str,
    ai_path: str | None,
    amputation_level: str,
    landmarks: dict | None,
    zone_params: dict,
    alignment_params: dict,
    strokes: list[dict],
):
    canon_up = load_mesh(canon_path)
    ai_mesh = load_mesh(ai_path) if ai_path else canon_up
    final_mesh, _ = apply_rectification(
        canon_up,
        amputation_level=amputation_level,
        landmarks=landmarks,
        zone_params=zone_params,
        alignment_params=alignment_params,
        brush_strokes=strokes,
    )
    delta_metrics = compute_delta_metrics(ai_mesh, final_mesh, canon_up, amputation_level)
    return final_mesh, delta_metrics


@router.put("/{case_id}/revisions/current", response_model=RectificationRevisionOut)
async def update_current_cad_revision(
    case_id: int,
    payload: CadUpdateRequest,
    db: Session = Depends(get_db),
    current_user: ClinicianUser = Depends(get_current_user),
):
    """Apply clinician zone sliders, alignment angles, trimlines, and 3D brush strokes; log delta vs AI."""
    case = get_case_or_404(db, case_id)
    rev = get_latest_revision(db, case_id)
    canon_asset = get_latest_mesh_asset(db, case_id, "canonical_up")
    if not rev or not canon_asset:
        raise HTTPException(status_code=400, detail="Generate an AI proposal (Layer 3) before editing in CAD Studio.")

    ai_asset = get_latest_mesh_asset(db, case_id, "ai_rp")
    lm_row = get_latest_landmark_set(db, case_id)
    landmarks = lm_row.landmarks_json if lm_row else None
    strokes = [s.model_dump() for s in payload.brush_strokes]

    final_mesh, delta_metrics = await run_in_threadpool(
        _apply_cad_update_cpu,
        canon_asset.file_path,
        ai_asset.file_path if ai_asset else None,
        case.amputation_level,
        landmarks,
        payload.zone_params,
        payload.alignment_params,
        strokes,
    )

    # Update latest final_rp mesh file in-place if already exists so interactive slider scrubbing doesn't bloat disk
    final_asset = get_latest_mesh_asset(db, case_id, "final_rp")
    if final_asset:
        await run_in_threadpool(save_mesh, final_mesh, final_asset.file_path)
        from app.geometry.mesh_repair import inspect_mesh

        qa = await run_in_threadpool(inspect_mesh, final_mesh)
        final_asset.vertex_count = qa["vertex_count"]
        final_asset.face_count = qa["face_count"]
        final_asset.volume_ml = qa["volume_ml"]
        final_asset.qa_report_json = qa
    else:
        final_asset = store_case_mesh(db, case, "final_rp", final_mesh)
    rev.zone_params_json = payload.zone_params
    rev.alignment_params_json = payload.alignment_params
    rev.trimline_params_json = payload.trimline_params
    rev.brush_strokes_json = strokes
    rev.final_rp_mesh_id = final_asset.id
    rev.delta_metrics_json = delta_metrics

    if payload.approve:
        rev.is_approved = True
        signer_id = current_user.signing_id or current_user.email or ""
        signer_label = f"{current_user.full_name} ({signer_id})" if signer_id else current_user.full_name
        rev.approved_by = payload.approved_by or signer_label or case.prescribing_clinician
        case.status = "cad_approved"

    db.commit()
    db.refresh(rev)
    return rev


@router.get("/{case_id}/trimline-preview")
def get_trimline_spline_points(case_id: int, db: Session = Depends(get_db)):
    """Return 3D closed-loop spline coordinates along the Final RP surface for Three.js overlay."""
    get_case_or_404(db, case_id)
    rev = get_latest_revision(db, case_id)
    final_asset = get_latest_mesh_asset(db, case_id, "final_rp")
    if not rev or not final_asset:
        raise HTTPException(status_code=404, detail="No Final RP revision available.")

    mesh = load_mesh(final_asset.file_path)
    if len(mesh.vertices) != CANONICAL_N_Z * CANONICAL_N_THETA + 1:
        return {"points": []}

    align = mesh.metadata.get("alignment_params")
    anat_verts = unalign_vertices(mesh.vertices, align)
    rings = anat_verts[:-1].reshape(CANONICAL_N_Z, CANONICAL_N_THETA, 3)
    z_min = float(anat_verts[-1, 2])
    z_max = float(np.max(rings[-1, :, 2]))
    trim_z = evaluate_trimline_heights(rev.trimline_params_json, z_min, z_max, CANONICAL_N_THETA)

    pts_list: list[list[float]] = []
    for j in range(CANONICAL_N_THETA):
        col = rings[:, j, :]
        zt = float(np.clip(trim_z[j], float(col[0, 2]), float(col[-1, 2])))
        x = float(np.interp(zt, col[:, 2], col[:, 0]))
        y = float(np.interp(zt, col[:, 2], col[:, 1]))
        pts_list.append([x, y, zt])
    pts_arr = apply_alignment_to_verts(np.array(pts_list, dtype=np.float64), align, z_min)
    return {"points": [[round(float(p[0]), 2), round(float(p[1]), 2), round(float(p[2]), 2)] for p in pts_arr]}


@router.get("/{case_id}/slice-profile")
def get_rectification_slice_profile(case_id: int, db: Session = Depends(get_db)):
    """Compare cross-sectional perimeter (mm & % reduction) between Canonical UP and Final RP."""
    get_case_or_404(db, case_id)
    up_asset = get_latest_mesh_asset(db, case_id, "canonical_up")
    final_asset = get_latest_mesh_asset(db, case_id, "final_rp")
    if not up_asset or not final_asset:
        raise HTTPException(status_code=404, detail="Canonical UP or Final RP missing.")

    up_mesh = load_mesh(up_asset.file_path)
    final_mesh = load_mesh(final_asset.file_path)
    p_up = compute_ring_perimeters(up_mesh)
    p_final = compute_ring_perimeters(final_mesh)
    if len(p_up) == 0 or len(p_final) == 0:
        return {"rings": []}

    rings_up = up_mesh.vertices[:-1].reshape(CANONICAL_N_Z, CANONICAL_N_THETA, 3)
    out = []
    for idx in range(2, CANONICAL_N_Z, 2):
        z_mm = float(np.mean(rings_up[idx, :, 2]))
        pct = 100.0 * (float(p_final[idx]) - float(p_up[idx])) / max(float(p_up[idx]), 1e-6)
        out.append({
            "ring": idx,
            "z_mm": round(z_mm, 1),
            "up_perimeter_mm": round(float(p_up[idx]), 1),
            "rp_perimeter_mm": round(float(p_final[idx]), 1),
            "change_pct": round(pct, 2),
        })
    return {"rings": out}
