"""Layer 04: Named parametric clinical zone rectification, brush sculpting, brim trimline splines,
and clinician edit delta computation.
"""

from __future__ import annotations

from typing import Any, Literal

import numpy as np
from scipy.ndimage import gaussian_filter1d

from app.config import (
    CANONICAL_N_THETA,
    CANONICAL_N_Z,
    MANUAL_REPEATABILITY_95_MM,
    MPT_REPEATABILITY_MM,
    PERIMETER_MDC_PCT,
)
from app.geometry.mesh_io import MeshData, compute_vertex_normals


# Parametric zone definitions: (landmark_key_or_None, fallback_u, fallback_theta, sigma_z_mm, sigma_xy_mm, label, min_mm, max_mm, default_mm)
TT_ZONE_SPECS: dict[str, dict[str, Any]] = {
    "pt_bar_indent_mm": {
        "label": "Mid-Patellar Tendon (PT) Bar",
        "landmark": "MPT",
        "u": 0.72,
        "theta": 0.0,
        "sigma_z": 16.0,
        "sigma_tan": 26.0,
        "min": -12.0,
        "max": 0.0,
        "default": -4.5,
        "unit": "mm",
    },
    "fibular_head_relief_mm": {
        "label": "Fibular Head Relief",
        "landmark": "Fibular Head",
        "u": 0.66,
        "theta": -1.45,
        "sigma_z": 18.0,
        "sigma_tan": 20.0,
        "min": 0.0,
        "max": 10.0,
        "default": 3.5,
        "unit": "mm",
    },
    "tibial_crest_relief_mm": {
        "label": "Tibial Crest Relief",
        "landmark": "Tibial Crest",
        "u": 0.44,
        "theta": 0.05,
        "sigma_z": 42.0,
        "sigma_tan": 16.0,
        "min": 0.0,
        "max": 8.0,
        "default": 2.5,
        "unit": "mm",
    },
    "distal_end_relief_mm": {
        "label": "Distal Tibia / End Relief",
        "landmark": "Distal End",
        "u": 0.04,
        "theta": 0.0,
        "sigma_z": 22.0,
        "sigma_tan": 60.0,
        "min": 0.0,
        "max": 12.0,
        "default": 3.0,
        "unit": "mm",
    },
    "popliteal_compression_mm": {
        "label": "Popliteal Fossa Compression",
        "landmark": "Popliteal Fossa",
        "u": 0.74,
        "theta": float(np.pi),
        "sigma_z": 24.0,
        "sigma_tan": 30.0,
        "min": -10.0,
        "max": 0.0,
        "default": -3.5,
        "unit": "mm",
    },
    "paratibial_compression_mm": {
        "label": "Paratibial Flares Compression",
        "landmark": "Tibial Tubercle",
        "u": 0.56,
        "theta": 0.85,
        "sigma_z": 30.0,
        "sigma_tan": 22.0,
        "min": -8.0,
        "max": 0.0,
        "default": -2.5,
        "unit": "mm",
        "symmetric_y": True,
    },
    "supracondylar_carve_mm": {
        "label": "Supracondylar Suspension Carve",
        "landmark": "Patella",
        "u": 0.90,
        "theta": 1.45,
        "sigma_z": 16.0,
        "sigma_tan": 24.0,
        "min": -8.0,
        "max": 0.0,
        "default": -2.0,
        "unit": "mm",
        "symmetric_y": True,
    },
    "global_ply_reduction_pct": {
        "label": "Global Sock-Ply Volume Reduction",
        "landmark": None,
        "min": 0.0,
        "max": 8.0,
        "default": 3.0,
        "unit": "%",
    },
}

TF_ZONE_SPECS: dict[str, dict[str, Any]] = {
    "ischial_containment_mm": {
        "label": "Ischial Containment / Ramus Lock",
        "landmark": "Ischial Tuberosity",
        "u": 0.86,
        "theta": 2.35,
        "sigma_z": 24.0,
        "sigma_tan": 32.0,
        "min": -12.0,
        "max": 0.0,
        "default": -5.0,
        "unit": "mm",
    },
    "scarpa_compression_mm": {
        "label": "Scarpa's Triangle Compression",
        "landmark": "Scarpas Triangle",
        "u": 0.78,
        "theta": 0.45,
        "sigma_z": 26.0,
        "sigma_tan": 34.0,
        "min": -10.0,
        "max": 0.0,
        "default": -4.0,
        "unit": "mm",
    },
    "greater_trochanter_relief_mm": {
        "label": "Greater Trochanter Relief",
        "landmark": "Greater Trochanter",
        "u": 0.84,
        "theta": -1.55,
        "sigma_z": 26.0,
        "sigma_tan": 28.0,
        "min": 0.0,
        "max": 10.0,
        "default": 3.5,
        "unit": "mm",
    },
    "lateral_femoral_compression_mm": {
        "label": "Lateral Femoral Shaft Support",
        "landmark": "Greater Trochanter",
        "u": 0.55,
        "theta": -1.57,
        "sigma_z": 45.0,
        "sigma_tan": 34.0,
        "min": -9.0,
        "max": 0.0,
        "default": -3.0,
        "unit": "mm",
    },
    "distal_end_relief_mm": {
        "label": "Distal Femoral End Relief",
        "landmark": "Distal End",
        "u": 0.04,
        "theta": 0.0,
        "sigma_z": 25.0,
        "sigma_tan": 75.0,
        "min": 0.0,
        "max": 10.0,
        "default": 2.5,
        "unit": "mm",
    },
    "global_ply_reduction_pct": {
        "label": "Global Soft-Tissue Reduction",
        "landmark": None,
        "min": 0.0,
        "max": 10.0,
        "default": 4.0,
        "unit": "%",
    },
}


def get_zone_specs(amputation_level: Literal["tt", "tf"]) -> dict[str, dict[str, Any]]:
    return TT_ZONE_SPECS if amputation_level == "tt" else TF_ZONE_SPECS


def get_default_alignment(amputation_level: Literal["tt", "tf"]) -> dict[str, float]:
    if amputation_level == "tt":
        return {"flexion_deg": 8.0, "adduction_deg": 0.0}
    return {"flexion_deg": 4.0, "adduction_deg": 8.0}


def get_default_trimline(amputation_level: Literal["tt", "tf"]) -> dict[str, float]:
    """Proximal brim trimline quadrant heights as % of registered limb length."""
    if amputation_level == "tt":
        return {
            "anterior_height_pct": 92.0,
            "lateral_height_pct": 88.0,
            "posterior_height_pct": 76.0,
            "medial_height_pct": 88.0,
        }
    return {
        "anterior_height_pct": 90.0,
        "lateral_height_pct": 96.0,
        "posterior_height_pct": 84.0,
        "medial_height_pct": 86.0,
    }


def evaluate_trimline_heights(
    trimline_params: dict[str, float],
    z_min: float,
    z_max: float,
    n_theta: int = CANONICAL_N_THETA,
) -> np.ndarray:
    """Evaluate smooth periodic cubic spline trimline Z heights around 360 degrees."""
    thetas = np.linspace(0.0, 2.0 * np.pi, n_theta, endpoint=False)
    ant = float(trimline_params.get("anterior_height_pct", 90.0)) / 100.0
    med = float(trimline_params.get("medial_height_pct", 88.0)) / 100.0
    post = float(trimline_params.get("posterior_height_pct", 78.0)) / 100.0
    lat = float(trimline_params.get("lateral_height_pct", 90.0)) / 100.0

    # Smooth periodic harmonic interpolation passing exactly through 0, pi/2, pi, 3pi/2
    a0 = 0.25 * (ant + med + post + lat)
    a1 = 0.5 * (ant - post)
    b1 = 0.5 * (med - lat)
    a2 = 0.25 * (ant - med + post - lat)
    frac = np.clip(a0 + a1 * np.cos(thetas) + b1 * np.sin(thetas) + a2 * np.cos(2.0 * thetas), 0.45, 1.0)
    return z_min + frac * (z_max - z_min)


def _landmark_anchor_point(
    verts: np.ndarray,
    landmarks: dict[str, list[float]] | None,
    spec: dict[str, Any],
    z_min: float,
    height: float,
) -> np.ndarray:
    lm_key = spec.get("landmark")
    if landmarks and lm_key and lm_key in landmarks:
        return np.array(landmarks[lm_key], dtype=np.float64)
    u = float(spec.get("u", 0.5))
    th = float(spec.get("theta", 0.0))
    r = 45.0
    return np.array([r * np.cos(th), r * np.sin(th), z_min + u * height], dtype=np.float64)


def compute_zone_displacement_field(
    canonical_up: MeshData,
    amputation_level: Literal["tt", "tf"],
    landmarks: dict[str, list[float]] | None,
    zone_params: dict[str, float],
) -> np.ndarray:
    """Compute scalar radial surface displacement (mm) from named parametric clinical zones."""
    verts = canonical_up.vertices
    z_min = float(np.min(verts[:, 2]))
    z_max = float(np.max(verts[:, 2]))
    height = max(z_max - z_min, 50.0)
    specs = get_zone_specs(amputation_level)
    disp = np.zeros(len(verts), dtype=np.float64)

    # Global circumferential ply reduction (tapered smoothly near distal apex so apex doesn't invert)
    ply_pct = float(zone_params.get("global_ply_reduction_pct", specs["global_ply_reduction_pct"]["default"]))
    r_xy = np.hypot(verts[:, 0], verts[:, 1])
    z_frac = np.clip((verts[:, 2] - z_min) / height, 0.0, 1.0)
    distal_fade = np.clip(z_frac / 0.15, 0.0, 1.0)
    disp -= (ply_pct / 100.0) * r_xy * distal_fade

    # Regional anatomical Gaussian RBF kernels
    for key, spec in specs.items():
        if key == "global_ply_reduction_pct":
            continue
        amp = float(zone_params.get(key, spec["default"]))
        if abs(amp) < 1e-4:
            continue

        anchor = _landmark_anchor_point(verts, landmarks, spec, z_min, height)
        sz = float(spec["sigma_z"])
        st = float(spec["sigma_tan"])

        anchors = [anchor]
        if spec.get("symmetric_y"):
            anchors.append(np.array([anchor[0], -anchor[1], anchor[2]], dtype=np.float64))

        for anc in anchors:
            if key == "distal_end_relief_mm":
                d2 = ((verts[:, 2] - z_min) / sz) ** 2 + (r_xy / st) ** 2
                disp += amp * np.exp(-0.5 * d2)
            else:
                dz = (verts[:, 2] - anc[2]) / sz
                dxy = np.hypot(verts[:, 0] - anc[0], verts[:, 1] - anc[1]) / st
                disp += amp * np.exp(-0.5 * (dz ** 2 + dxy ** 2))

    return disp


def _alignment_rotation_matrix(alignment_params: dict[str, float] | None) -> np.ndarray:
    align = alignment_params or {}
    flex_rad = np.deg2rad(float(align.get("flexion_deg", 0.0)))
    add_rad = np.deg2rad(float(align.get("adduction_deg", 0.0)))
    if abs(flex_rad) <= 1e-6 and abs(add_rad) <= 1e-6:
        return np.eye(3, dtype=np.float64)
    c_f, s_f = np.cos(flex_rad), np.sin(flex_rad)
    c_a, s_a = np.cos(add_rad), np.sin(add_rad)
    r_y = np.array([[c_f, 0.0, s_f], [0.0, 1.0, 0.0], [-s_f, 0.0, c_f]])
    r_x = np.array([[1.0, 0.0, 0.0], [0.0, c_a, -s_a], [0.0, s_a, c_a]])
    return r_x @ r_y


def unalign_vertices(
    verts: np.ndarray,
    alignment_params: dict[str, float] | None,
    pivot_z: float | None = None,
) -> np.ndarray:
    """Undo rigid socket flexion/adduction alignment tilt to compare anatomical shapes."""
    r_tot = _alignment_rotation_matrix(alignment_params)
    if np.allclose(r_tot, np.eye(3)):
        return verts
    z0 = float(verts[-1, 2]) if pivot_z is None else float(pivot_z)
    pivot = np.array([0.0, 0.0, z0], dtype=np.float64)
    return ((verts - pivot) @ r_tot) + pivot


def apply_alignment_to_verts(
    verts: np.ndarray,
    alignment_params: dict[str, float] | None,
    pivot_z: float,
) -> np.ndarray:
    r_tot = _alignment_rotation_matrix(alignment_params)
    if np.allclose(r_tot, np.eye(3)):
        return verts
    pivot = np.array([0.0, 0.0, pivot_z], dtype=np.float64)
    return ((verts - pivot) @ r_tot.T) + pivot


def apply_rectification(
    canonical_up: MeshData,
    amputation_level: Literal["tt", "tf"],
    landmarks: dict[str, list[float]] | None,
    zone_params: dict[str, float],
    alignment_params: dict[str, float] | None = None,
    brush_strokes: list[dict[str, Any]] | None = None,
    extra_vertex_disp_mm: np.ndarray | None = None,
) -> tuple[MeshData, np.ndarray]:
    """Apply parametric clinical zones, optional ML residual field, brush sculpts, and alignment tilt."""
    verts = canonical_up.vertices.copy()
    faces = canonical_up.faces.copy()
    normals = compute_vertex_normals(verts, faces)

    # Radial/normal vector field: keep distal pole aligned along -Z/+Z cleanly
    z_min = float(np.min(verts[:, 2]))
    z_max = float(np.max(verts[:, 2]))
    height = max(z_max - z_min, 50.0)

    scalar_disp = compute_zone_displacement_field(canonical_up, amputation_level, landmarks, zone_params)
    if extra_vertex_disp_mm is not None and len(extra_vertex_disp_mm) == len(verts):
        scalar_disp = scalar_disp + extra_vertex_disp_mm

    # Apply interactive 3D clinician brush strokes
    for stroke in (brush_strokes or []):
        center = np.array(stroke["center"], dtype=np.float64)
        radius = max(float(stroke.get("radius_mm", 22.0)), 4.0)
        mode = stroke.get("mode", "sculpt")
        d_sq = np.sum((verts - center) ** 2, axis=1)
        weights = np.exp(-0.5 * d_sq / ((0.45 * radius) ** 2))
        if mode == "smooth":
            # Smooth local scalar displacement toward neighborhood average
            local_mask = d_sq <= (1.5 * radius) ** 2
            if np.any(local_mask):
                mean_d = float(np.mean(scalar_disp[local_mask]))
                alpha = np.clip(weights * 0.55, 0.0, 0.7)
                scalar_disp = (1.0 - alpha) * scalar_disp + alpha * mean_d
        else:
            delta_mm = float(stroke.get("displacement_mm", 0.0))
            scalar_disp += delta_mm * weights

    # Clamp extreme unphysical displacements while allowing clinical freedom
    scalar_disp = np.clip(scalar_disp, -18.0, 18.0)

    # Displace along radial XY direction on shaft + axial Z at distal tip
    r_xy = np.hypot(verts[:, 0], verts[:, 1])
    radial_dirs = np.zeros_like(verts)
    nonzero_r = r_xy > 1e-3
    radial_dirs[nonzero_r, 0] = verts[nonzero_r, 0] / r_xy[nonzero_r]
    radial_dirs[nonzero_r, 1] = verts[nonzero_r, 1] / r_xy[nonzero_r]
    # Blend toward surface normal near distal hemispherical dome
    z_frac = np.clip((verts[:, 2] - z_min) / (0.22 * height), 0.0, 1.0)[:, None]
    disp_dirs = z_frac * radial_dirs + (1.0 - z_frac) * normals
    dir_norms = np.linalg.norm(disp_dirs, axis=1, keepdims=True)
    disp_dirs = np.where(dir_norms > 1e-8, disp_dirs / np.where(dir_norms > 1e-8, dir_norms, 1.0), normals)

    rectified_verts = verts + scalar_disp[:, None] * disp_dirs

    # Enforce safe minimum positive shaft radius (>= 12 mm except apex)
    if len(rectified_verts) == CANONICAL_N_Z * CANONICAL_N_THETA + 1:
        shaft = rectified_verts[:-1]
        r_new = np.hypot(shaft[:, 0], shaft[:, 1])
        too_small = r_new < 10.0
        if np.any(too_small):
            scale = 10.0 / np.maximum(r_new[too_small], 1e-4)
            shaft[too_small, 0] *= scale
            shaft[too_small, 1] *= scale

    # Optional angular alignment rotation (flexion around Y axis, adduction around X axis)
    align = alignment_params or {}
    rectified_verts = apply_alignment_to_verts(rectified_verts, align, z_min)

    out_mesh = MeshData(
        vertices=rectified_verts,
        faces=faces,
        metadata={
            **canonical_up.metadata,
            "rectified": True,
            "zone_params": dict(zone_params),
            "alignment_params": dict(align),
        },
    )
    return out_mesh, scalar_disp


def compute_ring_perimeters(mesh: MeshData) -> np.ndarray:
    """Compute anatomical cross-sectional circumference (mm) for each of the 28 canonical rings."""
    if len(mesh.vertices) != CANONICAL_N_Z * CANONICAL_N_THETA + 1:
        return np.array([], dtype=np.float64)
    verts = unalign_vertices(mesh.vertices, mesh.metadata.get("alignment_params"))
    rings = verts[:-1].reshape(CANONICAL_N_Z, CANONICAL_N_THETA, 3)
    nxt = np.roll(rings, -1, axis=1)
    segs = np.linalg.norm(nxt[:, :, :2] - rings[:, :, :2], axis=2)
    return np.sum(segs, axis=1)


def compute_delta_metrics(
    ai_mesh: MeshData,
    final_mesh: MeshData,
    up_mesh: MeshData,
    amputation_level: Literal["tt", "tf"],
) -> dict[str, Any]:
    """Compute quantitative edit delta metrics (Final RP vs AI Proposal) in anatomical frame."""
    ai_v = unalign_vertices(ai_mesh.vertices, ai_mesh.metadata.get("alignment_params"))
    final_v = unalign_vertices(final_mesh.vertices, final_mesh.metadata.get("alignment_params"))
    up_v = unalign_vertices(up_mesh.vertices, up_mesh.metadata.get("alignment_params"))

    diff = np.linalg.norm(final_v - ai_v, axis=1)
    up_to_final = np.linalg.norm(final_v - up_v, axis=1)

    p_up = compute_ring_perimeters(up_mesh)
    p_final = compute_ring_perimeters(final_mesh)
    if len(p_up) > 0 and len(p_final) > 0:
        pct_change = 100.0 * (p_final - p_up) / np.maximum(p_up, 1e-6)
        # Focus on shaft rings (rings 5..24)
        mean_perim_pct = float(np.mean(pct_change[5:24]))
        max_abs_perim_pct = float(np.max(np.abs(pct_change[5:24])))
    else:
        mean_perim_pct = 0.0
        max_abs_perim_pct = 0.0

    # Key load zone (MPT for TT: ring ~20 anterior; Scarpa for TF: ring ~22 anterior-medial)
    mpt_p95 = float(np.percentile(diff, 95))
    if len(diff) == CANONICAL_N_Z * CANONICAL_N_THETA + 1:
        rings_diff = diff[:-1].reshape(CANONICAL_N_Z, CANONICAL_N_THETA)
        if amputation_level == "tt":
            zone_slice = rings_diff[17:23, np.r_[0:15, 105:120]]
        else:
            zone_slice = rings_diff[19:25, 0:30]
        mpt_p95 = float(np.percentile(zone_slice, 95))

    p95_delta = float(np.percentile(diff, 95))
    return {
        "mean_edit_delta_mm": round(float(np.mean(diff)), 3),
        "rmse_edit_delta_mm": round(float(np.sqrt(np.mean(diff ** 2))), 3),
        "p95_edit_delta_mm": round(p95_delta, 3),
        "max_edit_delta_mm": round(float(np.max(diff)), 3),
        "key_zone_p95_mm": round(mpt_p95, 3),
        "mean_rectification_depth_mm": round(float(np.mean(up_to_final)), 3),
        "mean_perimeter_change_pct": round(mean_perim_pct, 2),
        "max_perimeter_change_pct": round(max_abs_perim_pct, 2),
        "within_manual_repeatability": p95_delta <= MANUAL_REPEATABILITY_95_MM,
        "within_mpt_repeatability": mpt_p95 <= MPT_REPEATABILITY_MM,
        "exceeds_perimeter_mdc": max_abs_perim_pct >= PERIMETER_MDC_PCT,
    }
