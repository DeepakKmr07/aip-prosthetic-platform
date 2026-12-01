"""Central configuration, clinical constants, ISO 10328 / 10993 safety rules, and security boundaries."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent


def _load_local_dotenv() -> None:
    """Load backend/.env defaults when running locally (never during pytest)."""
    if "pytest" in sys.modules or os.environ.get("PYTEST_CURRENT_TEST"):
        return
    env_file = BASE_DIR / ".env"
    if not env_file.is_file():
        return
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in {"'", '"'}:
            val = val[1:-1]
        if key:
            os.environ.setdefault(key, val)


_load_local_dotenv()


def get_data_dir() -> Path:
    """Return the active workspace data directory, honoring AIP_DATA_DIR."""
    env_dir = os.environ.get("AIP_DATA_DIR")
    path = Path(env_dir) if env_dir else (BASE_DIR / "data")
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_meshes_dir() -> Path:
    path = get_data_dir() / "meshes"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_models_dir() -> Path:
    path = get_data_dir() / "models"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_exports_dir() -> Path:
    path = get_data_dir() / "exports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_slicer_dir() -> Path:
    path = get_data_dir() / "slicer"
    path.mkdir(parents=True, exist_ok=True)
    return path


# Network, upload, and geometry DoS boundaries (SEC-01, SEC-02, SEC-04)
CORS_ALLOWED_ORIGINS: list[str] = [
    origin.strip()
    for origin in os.environ.get(
        "AIP_CORS_ORIGINS",
        "http://127.0.0.1:8000,http://localhost:8000,http://localhost:5173,http://127.0.0.1:5173,https://aip-studio.deepakofficial0796.workers.dev",
    ).split(",")
    if origin.strip()
]
_railway_domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "").strip()
if _railway_domain:
    _railway_origin = f"https://{_railway_domain}"
    if _railway_origin not in CORS_ALLOWED_ORIGINS:
        CORS_ALLOWED_ORIGINS.append(_railway_origin)
MAX_UPLOAD_BYTES: int = int(os.environ.get("AIP_MAX_UPLOAD_MB", "50")) * 1024 * 1024
MAX_MESH_VERTICES: int = int(os.environ.get("AIP_MAX_MESH_VERTICES", "250000"))
MAX_MESH_FACES: int = int(os.environ.get("AIP_MAX_MESH_FACES", "500000"))

# Canonical mesh resolution: 28 axial rings x 120 angular samples (3.0 deg) + 1 distal apex = 3,361 vertices.
CANONICAL_N_THETA = 120
CANONICAL_N_Z = 28
CANONICAL_VERTEX_COUNT = CANONICAL_N_Z * CANONICAL_N_THETA + 1  # 3361

# Clinical & validation benchmarks from literature (NHS EG / Politecnico di Milano)
MANUAL_REPEATABILITY_95_MM = 3.60
MPT_REPEATABILITY_MM = 2.87
PERIMETER_MDC_PCT = 3.53

# Standard distal prosthetic adapter bolt geometry (4-hole titanium/steel pyramid receiver)
PYRAMID_BOLT_CIRCLE_MM = 36.0
PYRAMID_SQUARE_SPACING_MM = 25.4


@dataclass(frozen=True)
class MaterialProfile:
    id: str
    name: str
    min_wall_mm: float
    default_wall_mm: float
    is_positive_mold: bool
    requires_distal_boss: bool
    iso_note: str
    infill_pct: int = 100
    layer_height_mm: float = 0.08
    clinical_scope: str = "definitive"  # definitive | check_trial | mold
    iso10993_skin_safe: bool = True
    biocompatibility_note: str = "ISO 10993-5 (cytotoxicity) & ISO 10993-10 (irritation/sensitization) compliant when post-processed."
    post_processing_steps: tuple[str, ...] = (
        "Complete loose powder removal / compressed-air depowdering",
        "Chemical vapor smoothing or fine wet-sanding + ultrasonic wash",
        "Check 4-hole M6 titanium pyramid flush fit & torque spec before gait trial",
    )


MATERIAL_PROFILES: dict[str, MaterialProfile] = {
    "mjf_pa12": MaterialProfile(
        id="mjf_pa12",
        name="HP MJF 3D Print — PA12 Nylon",
        min_wall_mm=6.0,
        default_wall_mm=6.5,
        is_positive_mold=False,
        requires_distal_boss=True,
        iso_note="HP MJF PA12 requires >= 6.0 mm uniform wall thickness with filleted 4-hole distal pyramid boss and 4 reinforcement T-channels.",
        infill_pct=100,
        layer_height_mm=0.08,
        clinical_scope="definitive",
        iso10993_skin_safe=True,
        biocompatibility_note="HP 3D HR PA12 meets ISO 10993-5 / 10993-10 for prolonged skin contact after depowdering and vapor smoothing.",
        post_processing_steps=(
            "Glass-bead depowdering of inner cavity and 4 distal M6 T-channels",
            "Vapor/chemical smoothing to seal micro-porosity against sweat & bacteria",
            "Torque-check 4-hole titanium pyramid receiver & visual dye/caliper audit",
        ),
    ),
    "fdm_pla": MaterialProfile(
        id="fdm_pla",
        name="FDM 3D Print — Reinforced PLA (40% Infill, Check Socket)",
        min_wall_mm=7.0,
        default_wall_mm=7.5,
        is_positive_mold=False,
        requires_distal_boss=True,
        iso_note="Peer-reviewed ISO 10328 check-socket protocol for FDM PLA requires >= 7.0 mm wall, 40% gyroid infill, and 0.4 mm layer height (trial use only; unreinforced FDM fatigues after ~1–2 yrs).",
        infill_pct=40,
        layer_height_mm=0.40,
        clinical_scope="check_trial",
        iso10993_skin_safe=False,
        biocompatibility_note="Diagnostic/trial check socket only: wear over validated medical silicone/TPE liner; do not dispense for permanent multi-year daily ambulation.",
        post_processing_steps=(
            "Remove brim supports and deburr proximal trimline lip",
            "Verify 4-hole distal M6 bolt seat & steel washer backing against compressive creep",
            "Seal interior stair-stepping and dispense strictly for supervised check-socket fitting",
        ),
    ),
    "cf_reinforced": MaterialProfile(
        id="cf_reinforced",
        name="Continuous Carbon-Fiber Reinforced Print (VA-MADE)",
        min_wall_mm=5.0,
        default_wall_mm=5.5,
        is_positive_mold=False,
        requires_distal_boss=True,
        iso_note="Continuous carbon-fiber reinforcement achieves ISO 10328 P6 (>125 kg) and 3,000,000 fatigue cycles at >= 5.0 mm wall.",
        infill_pct=100,
        layer_height_mm=0.20,
        clinical_scope="definitive",
        iso10993_skin_safe=True,
        biocompatibility_note="PA11/PA12 matrix with internal continuous CF roving; biocompatible after epoxy/vapor skin sealing and depowdering.",
        post_processing_steps=(
            "Seal exposed carbon/nylon transitions with biocompatible clear coat",
            "Deburr and inspect distal 4-bolt pyramid boss seating plateau",
            "Static proof-load check prior to definitive patient delivery",
        ),
    ),
    "cnc_carve": MaterialProfile(
        id="cnc_carve",
        name="CNC Foam Carving -> Carbon/Thermoplastic Layup",
        min_wall_mm=3.0,
        default_wall_mm=4.0,
        is_positive_mold=True,
        requires_distal_boss=False,
        iso_note="Exports a watertight positive rectified mold (with proximal mandrel extension) for traditional carbon lamination or vacuum thermoforming.",
        infill_pct=100,
        layer_height_mm=0.0,
        clinical_scope="mold",
        iso10993_skin_safe=True,
        biocompatibility_note="Positive tooling model for medical-grade vacuum thermoforming (PETG/PP) or prepreg carbon lamination.",
        post_processing_steps=(
            "Mill polyurethane positive blank and sand blend transitions",
            "Pull heated thermoplastic or laminate carbon layup over mold",
            "Finish proximal brim flare and mount distal pyramid hardware",
        ),
    ),
}


ISO_P_CLASSES = {
    "P3": {"max_kg": 60.0, "boss_radius_mm": 22.0, "rib_height_mm": 2.0, "label": "P3 (<= 60 kg)"},
    "P4": {"max_kg": 80.0, "boss_radius_mm": 24.0, "rib_height_mm": 2.5, "label": "P4 (<= 80 kg)"},
    "P5": {"max_kg": 100.0, "boss_radius_mm": 26.0, "rib_height_mm": 3.0, "label": "P5 (<= 100 kg)"},
    "P6": {"max_kg": 150.0, "boss_radius_mm": 28.0, "rib_height_mm": 3.5, "label": "P6 (> 100 kg)"},
}
