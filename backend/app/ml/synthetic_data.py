"""Section 06 Step 1: Programmatic synthetic UP/RP pair generator & archive pair registration."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import numpy as np

from app.config import get_meshes_dir
from app.geometry.landmarks import auto_estimate_landmarks
from app.geometry.mesh_io import save_mesh
from app.geometry.rectification import apply_rectification
from app.geometry.registration import register_to_canonical_grid
from app.geometry.sample_limbs import generate_sample_limb
from app.ml.rules_engine import propose_tier0_params


def generate_synthetic_up_rp_pairs(
    amputation_level: Literal["tt", "tf"] = "tt",
    count: int = 24,
    seed: int = 101,
    start_index: int = 1,
) -> list[dict[str, Any]]:
    """Generate realistic paired canonical UP/RP STL meshes with ground-truth clinical metadata."""
    rng = np.random.default_rng(seed)
    out_dir = get_meshes_dir() / "training_pairs" / amputation_level
    out_dir.mkdir(parents=True, exist_ok=True)

    etiologies = ["trauma", "vascular", "trauma", "oncology", "congenital"]
    tissues = ["firm", "moderate", "compliant"]
    suspensions = ["suction", "vacuum", "pin", "supracondylar"] if amputation_level == "tt" else ["suction", "vacuum", "lanyard"]
    k_levels = ["K2", "K3", "K4"]

    generated: list[dict[str, Any]] = []
    for idx in range(count):
        seq = start_index + idx
        pair_code = f"SYN-{amputation_level.upper()}-{seed}-{seq:04d}"
        c_scale = float(rng.uniform(0.84, 1.18))
        limb_len = float(rng.uniform(165.0, 235.0) if amputation_level == "tt" else rng.uniform(230.0, 315.0))
        meta = {
            "amputation_level": amputation_level,
            "age": int(rng.integers(24, 78)),
            "etiology": str(rng.choice(etiologies)),
            "time_since_amputation_months": int(rng.integers(4, 120)),
            "weight_kg": round(float(rng.uniform(55.0, 112.0)), 1),
            "liner_thickness_mm": float(rng.choice([0.0, 3.0, 6.0])),
            "soft_tissue_profile": str(rng.choice(tissues)),
            "suspension_type": str(rng.choice(suspensions)),
            "activity_k_level": str(rng.choice(k_levels)),
        }

        raw_limb = generate_sample_limb(
            amputation_level=amputation_level,
            side="L",
            seed=int(seed * 1000 + seq),
            circumference_scale=c_scale,
            length_mm=limb_len,
        )
        lm = auto_estimate_landmarks(raw_limb, amputation_level=amputation_level, side="L")
        canonical_up, canonical_lm, _ = register_to_canonical_grid(raw_limb, lm, amputation_level=amputation_level, side="L")

        # Clinical baseline + clinician individual variation correlated with morphology
        proposal = propose_tier0_params(meta)
        zone_params = dict(proposal["zone_params"])
        for k, v in list(zone_params.items()):
            jitter = float(rng.normal(0.0, 0.45 if k != "global_ply_reduction_pct" else 0.3))
            if k == "global_ply_reduction_pct":
                zone_params[k] = round(float(np.clip(v + jitter, 1.0, 7.5)), 2)
            elif v < 0:
                zone_params[k] = round(float(np.clip(v + jitter, -11.0, 0.0)), 2)
            else:
                zone_params[k] = round(float(np.clip(v + jitter, 0.0, 9.5)), 2)

        meta["zone_params"] = zone_params
        canonical_rp, _ = apply_rectification(
            canonical_up,
            amputation_level=amputation_level,
            landmarks=canonical_lm,
            zone_params=zone_params,
            alignment_params=None,  # Keep canonical frame aligned for PCA/ADM training
        )

        up_path = out_dir / f"{pair_code}_UP.ply"
        rp_path = out_dir / f"{pair_code}_RP.ply"
        save_mesh(canonical_up, up_path)
        save_mesh(canonical_rp, rp_path)

        generated.append(
            {
                "amputation_level": amputation_level,
                "source_type": "synthetic",
                "pair_code": pair_code,
                "up_mesh_path": str(up_path),
                "rp_mesh_path": str(rp_path),
                "metadata": meta,
                "scs_weight": round(float(rng.uniform(0.85, 1.0)), 2),
            }
        )

    return generated
