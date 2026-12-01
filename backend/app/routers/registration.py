"""Layer 02 router: Anatomical landmarking, R-to-L mirroring, and canonical 3,361-vertex registration."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.config import (
    CANONICAL_VERTEX_COUNT,
    ISO_P_CLASSES,
    MANUAL_REPEATABILITY_95_MM,
    MATERIAL_PROFILES,
    MPT_REPEATABILITY_MM,
    PERIMETER_MDC_PCT,
)
from app.database import get_db
from app.geometry.landmarks import auto_estimate_landmarks, get_landmark_specs, mirror_landmarks_lr
from app.geometry.mesh_io import load_mesh
from app.geometry.rectification import get_zone_specs
from app.geometry.registration import register_to_canonical_grid
from app.i18n import (
    ISO_CLASS_LABELS_IT,
    LANDMARK_LABELS_IT,
    MATERIAL_IT,
    SYMPTOMS_IT,
    ZONE_LABELS_IT,
    normalize_lang,
)
from app.ml.rules_engine import PROPOSITIONAL_SYMPTOMS
from app.models import LandmarkSet
from app.schemas import LandmarkSetOut, LandmarksSaveRequest
from app.services import get_case_or_404, get_latest_mesh_asset, store_case_mesh

router = APIRouter(tags=["Layer 2: Landmarking & Registration"])


def _localize_specs(lang: str) -> dict:
    loc = normalize_lang(lang)

    def _lm_dict(level: str):
        out = {}
        for k, (zf, th, desc) in get_landmark_specs(level).items():
            it_pair = LANDMARK_LABELS_IT.get(k)
            out[k] = {
                "label": it_pair[0] if (loc == "it" and it_pair) else k,
                "z_frac": zf,
                "theta": th,
                "description": it_pair[1] if (loc == "it" and it_pair) else desc,
            }
        return out

    def _zone_dict(level: str):
        out = {}
        for k, spec in get_zone_specs(level).items():
            item = dict(spec)
            if loc == "it" and k in ZONE_LABELS_IT:
                item["label"] = ZONE_LABELS_IT[k]
            out[k] = item
        return out

    materials = {}
    for k, v in MATERIAL_PROFILES.items():
        it_m = MATERIAL_IT.get(k, {})
        materials[k] = {
            "id": v.id,
            "name": str(it_m.get("name", v.name)) if loc == "it" else v.name,
            "min_wall_mm": v.min_wall_mm,
            "default_wall_mm": v.default_wall_mm,
            "is_positive_mold": v.is_positive_mold,
            "requires_distal_boss": v.requires_distal_boss,
            "infill_pct": v.infill_pct,
            "layer_height_mm": v.layer_height_mm,
            "clinical_scope": v.clinical_scope,
            "iso10993_skin_safe": v.iso10993_skin_safe,
            "biocompatibility_note": str(it_m.get("biocompatibility_note", v.biocompatibility_note))
            if loc == "it"
            else v.biocompatibility_note,
            "post_processing_steps": list(it_m.get("post_processing_steps", v.post_processing_steps))
            if loc == "it"
            else list(v.post_processing_steps),
            "iso_note": str(it_m.get("iso_note", v.iso_note)) if loc == "it" else v.iso_note,
        }

    symptoms = {}
    for k, s in PROPOSITIONAL_SYMPTOMS.items():
        symptoms[k] = {
            "label": SYMPTOMS_IT.get(k, s["label"]) if loc == "it" else s["label"],
            "levels": s["levels"],
        }

    iso_classes = {}
    for k, v in ISO_P_CLASSES.items():
        item = dict(v)
        if loc == "it" and k in ISO_CLASS_LABELS_IT:
            item["label"] = ISO_CLASS_LABELS_IT[k]
        iso_classes[k] = item

    return {
        "lang": loc,
        "canonical_vertex_count": CANONICAL_VERTEX_COUNT,
        "benchmarks": {
            "manual_repeatability_95_mm": MANUAL_REPEATABILITY_95_MM,
            "mpt_repeatability_mm": MPT_REPEATABILITY_MM,
            "perimeter_mdc_pct": PERIMETER_MDC_PCT,
        },
        "landmarks": {"tt": _lm_dict("tt"), "tf": _lm_dict("tf")},
        "zones": {"tt": _zone_dict("tt"), "tf": _zone_dict("tf")},
        "materials": materials,
        "iso_p_classes": iso_classes,
        "symptoms": symptoms,
    }


@router.get("/api/meta/specs")
def get_platform_specs(lang: str = Query("en")):
    """Return authoritative clinical specs, landmarks, zones, ISO materials, and symptoms in EN or IT."""
    return _localize_specs(lang)


def _auto_register_cpu(raw_path: str, amputation_level: str, side: str):
    raw_mesh = load_mesh(raw_path)
    raw_lm = auto_estimate_landmarks(raw_mesh, amputation_level=amputation_level, side=side)
    return register_to_canonical_grid(raw_mesh, raw_lm, amputation_level=amputation_level, side=side)


@router.post("/api/cases/{case_id}/landmarks/auto", response_model=LandmarkSetOut)
async def auto_landmark_and_register(case_id: int, db: Session = Depends(get_db)):
    """Detect landmarks on raw_up scan and perform SVD+RBF+ICP canonical registration."""
    case = get_case_or_404(db, case_id)
    raw_asset = get_latest_mesh_asset(db, case_id, "raw_up")
    if not raw_asset:
        raise HTTPException(status_code=400, detail="Upload or generate a baseline raw scan first.")

    canon_up, canon_lm, metrics = await run_in_threadpool(
        _auto_register_cpu,
        raw_asset.file_path,
        case.amputation_level,
        case.side,
    )
    store_case_mesh(db, case, "canonical_up", canon_up, extra_qa={"registration": metrics})

    lm_row = LandmarkSet(
        case_id=case.id,
        source="auto",
        landmarks_json=canon_lm,
        registration_metrics_json=metrics,
        verified_by_clinician=False,
    )
    db.add(lm_row)
    case.status = "registered"
    db.commit()
    db.refresh(lm_row)
    return lm_row


def _manual_register_cpu(raw_path: str, landmarks: dict, amputation_level: str, side: str):
    raw_mesh = load_mesh(raw_path)
    return register_to_canonical_grid(raw_mesh, landmarks, amputation_level=amputation_level, side=side)


@router.put("/api/cases/{case_id}/landmarks", response_model=LandmarkSetOut)
async def save_clinician_landmarks(case_id: int, payload: LandmarksSaveRequest, db: Session = Depends(get_db)):
    """Save clinician-placed/edited landmarks and update canonical registration."""
    case = get_case_or_404(db, case_id)
    raw_asset = get_latest_mesh_asset(db, case_id, "raw_up")
    canon_asset = get_latest_mesh_asset(db, case_id, "canonical_up")
    if not raw_asset:
        raise HTTPException(status_code=400, detail="Baseline scan missing.")

    # When landmarks are edited on the canonical Left viewport, mirror back to raw side if Right
    lm_for_raw = mirror_landmarks_lr(payload.landmarks) if (canon_asset and case.side == "R") else payload.landmarks
    canon_up, canon_lm, metrics = await run_in_threadpool(
        _manual_register_cpu,
        raw_asset.file_path,
        lm_for_raw,
        case.amputation_level,
        case.side,
    )
    store_case_mesh(db, case, "canonical_up", canon_up, extra_qa={"registration": metrics})

    lm_row = LandmarkSet(
        case_id=case.id,
        source="clinician",
        landmarks_json=canon_lm,
        registration_metrics_json=metrics,
        verified_by_clinician=payload.verified_by_clinician,
    )
    db.add(lm_row)
    case.status = "registered"
    db.commit()
    db.refresh(lm_row)
    return lm_row
