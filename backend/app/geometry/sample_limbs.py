"""Anatomically realistic synthetic residual limb mesh generator (Transtibial & Transfemoral).

Coordinate frame convention (canonical Left limb):
  +X = Anterior (Patella / Scarpa's triangle side)
  +Y = Medial (opposite Fibula / lateral trochanter is -Y)
  +Z = Proximal (0 mm = Distal end, +Z = knee/pelvis proximal direction)
"""

from __future__ import annotations

from typing import Literal

import numpy as np

from app.config import CANONICAL_N_THETA, CANONICAL_N_Z
from app.geometry.mesh_io import MeshData, loft_rings_to_closed_mesh


def _gaussian_bump(z_norm: np.ndarray, theta: np.ndarray, z0: float, t0: float, sz: float, st: float, amp: float) -> np.ndarray:
    d_theta = np.arctan2(np.sin(theta - t0), np.cos(theta - t0))
    return amp * np.exp(-0.5 * (((z_norm - z0) / sz) ** 2 + (d_theta / st) ** 2))


def generate_sample_limb(
    amputation_level: Literal["tt", "tf"] = "tt",
    side: Literal["L", "R"] = "L",
    seed: int = 42,
    circumference_scale: float = 1.0,
    length_mm: float | None = None,
    n_z: int = CANONICAL_N_Z,
    n_theta: int = CANONICAL_N_THETA,
) -> MeshData:
    """Generate a watertight, anatomically contoured residual limb mesh in mm."""
    rng = np.random.default_rng(seed)
    thetas = np.linspace(0.0, 2.0 * np.pi, n_theta, endpoint=False)

    if amputation_level == "tt":
        total_len = float(length_mm if length_mm is not None else rng.uniform(175.0, 225.0))
        base_r_distal = 34.0 * circumference_scale * rng.uniform(0.95, 1.05)
        base_r_prox = 54.0 * circumference_scale * rng.uniform(0.95, 1.05)
    else:
        total_len = float(length_mm if length_mm is not None else rng.uniform(240.0, 310.0))
        base_r_distal = 48.0 * circumference_scale * rng.uniform(0.95, 1.05)
        base_r_prox = 82.0 * circumference_scale * rng.uniform(0.95, 1.05)

    rings: list[np.ndarray] = []
    # Smooth hemispherical dome at distal tip -> anatomical shaft -> proximal flares
    u_vals = np.linspace(0.04, 1.0, n_z)
    for u in u_vals:
        z_mm = u * total_len
        # Taper profile + hemispherical tip rounding
        tip_factor = np.sqrt(np.clip(u / 0.16, 0.0, 1.0)) if u < 0.16 else 1.0
        r_shaft = base_r_distal + (base_r_prox - base_r_distal) * (u ** 0.72)
        r = tip_factor * r_shaft

        if amputation_level == "tt":
            # Subtle triangular tibia-fibula cross-section + anatomical landmarks (Left: +Y medial, -Y lateral, +X anterior)
            r = r * (1.0 + 0.045 * np.cos(thetas - 0.15) - 0.03 * np.cos(2.0 * thetas))
            # Patellar bulge (+X anterior, top)
            r += _gaussian_bump(u, thetas, 0.88, 0.0, 0.09, 0.42, 6.5)
            # Mid-Patellar Tendon (MPT) slight natural shelf below patella
            r += _gaussian_bump(u, thetas, 0.72, 0.0, 0.06, 0.38, -2.0)
            # Tibial tubercle
            r += _gaussian_bump(u, thetas, 0.62, 0.04, 0.07, 0.25, 3.2)
            # Tibial crest ridge along anterior shaft
            r += _gaussian_bump(u, thetas, 0.40, 0.05, 0.22, 0.20, 3.0)
            # Lateral fibular head prominence (Left limb lateral = -pi/2)
            r += _gaussian_bump(u, thetas, 0.66, -1.45, 0.08, 0.30, 5.2)
            # Distal fibula cut end
            r += _gaussian_bump(u, thetas, 0.22, -1.45, 0.08, 0.28, 2.5)
            # Popliteal fossa / gastrocnemius bulk posterior (pi)
            r += _gaussian_bump(u, thetas, 0.74, np.pi, 0.12, 0.55, -3.5)
            r += _gaussian_bump(u, thetas, 0.46, np.pi, 0.18, 0.65, 4.5)
        else:
            # Transfemoral elliptical profile (wider mediolaterally near proximal brim)
            r = r * (1.0 - 0.06 * np.cos(2.0 * thetas) + 0.03 * np.cos(thetas))
            # Greater trochanter lateral prominence (-pi/2)
            r += _gaussian_bump(u, thetas, 0.84, -1.55, 0.11, 0.40, 8.5)
            # Ischial tuberosity / gluteal fold posterior-medial (2.35 rad)
            r += _gaussian_bump(u, thetas, 0.86, 2.35, 0.10, 0.42, 7.0)
            # Scarpa's triangle anterior-medial (+0.45 rad)
            r += _gaussian_bump(u, thetas, 0.78, 0.45, 0.11, 0.45, -4.0)
            # Medial adductor musculature (+pi/2)
            r += _gaussian_bump(u, thetas, 0.68, 1.55, 0.16, 0.50, 4.0)

        # Patient-specific organic micro-variation
        r += rng.normal(0.0, 0.35, size=n_theta) * 0.4 + 1.2 * np.sin(3.0 * thetas + rng.uniform(0, 3.14)) * (0.2 + 0.4 * u)

        xs = r * np.cos(thetas)
        ys = r * np.sin(thetas)
        zs = np.full(n_theta, z_mm)
        rings.append(np.column_stack([xs, ys, zs]))

    mesh = loft_rings_to_closed_mesh(
        rings,
        metadata={
            "source_format": "synthetic_limb_scan",
            "amputation_level": amputation_level,
            "side": side,
            "length_mm": round(total_len, 2),
        },
    )

    if side == "R":
        # Mirror across X-Z plane (flip Y -> -Y so lateral/medial swap) and keep outward face winding
        mesh.vertices[:, 1] *= -1.0
        mesh.faces = mesh.faces[:, [0, 2, 1]]

    return mesh
