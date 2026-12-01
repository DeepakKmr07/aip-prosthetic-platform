"""Level-specific anatomical landmark definitions, auto-estimation, and R-to-L mirroring."""

from __future__ import annotations

from typing import Any, Literal

import numpy as np
from scipy.spatial import cKDTree

from app.geometry.mesh_io import MeshData

# Canonical Left-limb normalized (z_frac, theta_rad) template definitions
# Frame: +X anterior (theta=0), +Y medial (theta=+pi/2), -Y lateral (theta=-pi/2), +Z proximal
TT_LANDMARK_SPECS: dict[str, tuple[float, float, str]] = {
    "MPT": (0.72, 0.0, "Mid-Patellar Tendon (primary load bar)"),
    "Patella": (0.88, 0.0, "Distal/mid Patella apex"),
    "Tibial Tubercle": (0.62, 0.04, "Anterior tibial tuberosity"),
    "Tibial Crest": (0.40, 0.05, "Anterior tibial crest mid-shaft"),
    "Fibular Head": (0.66, -1.45, "Lateral fibular head (mandatory relief)"),
    "Distal Fibula": (0.22, -1.45, "Distal fibular cut end"),
    "Distal Tibia": (0.14, 0.10, "Distal tibial anterior-inferior end"),
    "Popliteal Fossa": (0.74, float(np.pi), "Posterior popliteal depression"),
    "Distal End": (0.0, 0.0, "Distal residual limb apex"),
}

TF_LANDMARK_SPECS: dict[str, tuple[float, float, str]] = {
    "Ischial Tuberosity": (0.86, 2.35, "Type A: Palpated ischial tuberosity shelf"),
    "Greater Trochanter": (0.84, -1.55, "Type A: Lateral greater trochanter prominence"),
    "Scarpas Triangle": (0.78, 0.45, "Type A: Anterior-medial femoral triangle"),
    "Femur Axis Proximal": (0.92, 0.0, "Type G: Longitudinal femur axis proximal reference"),
    "Distal End": (0.0, 0.0, "Type G: Distal residual limb apex"),
    "Brim Medial": (0.88, float(np.pi / 2), "Type B: Proximal medial adductor trimline"),
    "Brim Lateral": (0.95, float(-np.pi / 2), "Type B: Proximal lateral trochanter trimline"),
    "Brim Anterior": (0.90, 0.0, "Type B: Proximal anterior trimline"),
    "Brim Posterior": (0.85, float(np.pi), "Type B: Proximal posterior ischial seat"),
}


def get_landmark_specs(amputation_level: Literal["tt", "tf"]) -> dict[str, tuple[float, float, str]]:
    return TT_LANDMARK_SPECS if amputation_level == "tt" else TF_LANDMARK_SPECS


def mirror_mesh_lr(mesh: MeshData) -> MeshData:
    """Mirror a mesh across the X-Z plane (Y -> -Y) and invert triangle winding to preserve outward normals."""
    mirrored = mesh.copy()
    mirrored.vertices[:, 1] *= -1.0
    mirrored.faces = mirrored.faces[:, [0, 2, 1]]
    return mirrored


def mirror_landmarks_lr(landmarks: dict[str, list[float]]) -> dict[str, list[float]]:
    """Mirror 3D landmark coordinates across Y=0 (Left <-> Right canonical conversion)."""
    return {name: [float(pt[0]), float(-pt[1]), float(pt[2])] for name, pt in landmarks.items()}


def _sample_surface_at_cylindrical(
    verts: np.ndarray,
    z_target: float,
    theta_target: float,
    z_tol: float = 12.0,
) -> np.ndarray:
    """Find the closest surface point at normalized height z_target and angle theta_target."""
    if abs(z_target) < 1e-6:
        idx = int(np.argmin(verts[:, 2]))
        return verts[idx].copy()

    # Select points near target Z
    dz = np.abs(verts[:, 2] - z_target)
    band = verts[dz <= z_tol]
    if len(band) < 6:
        band = verts[np.argsort(dz)[:24]]

    cx, cy = float(np.mean(band[:, 0])), float(np.mean(band[:, 1]))
    ang = np.arctan2(band[:, 1] - cy, band[:, 0] - cx)
    d_ang = np.abs(np.arctan2(np.sin(ang - theta_target), np.cos(ang - theta_target)))
    d_z = np.abs(band[:, 2] - z_target) / max(z_tol, 1.0)
    score = d_ang + 0.35 * d_z
    return band[int(np.argmin(score))].copy()


def assess_mesh_orientation_confidence(mesh: MeshData) -> dict[str, Any]:
    """Evaluate PCA axis ratios and Z/X alignment to flag scans requiring visual +X anterior check."""
    verts = mesh.vertices
    if len(verts) < 6:
        return {
            "confidence": "low",
            "requires_anterior_check": True,
            "axis_z_abs": 0.0,
            "elongation_ratio": 1.0,
            "transverse_ratio": 1.0,
            "pca_yaw_offset_deg": 0.0,
            "warning_code": "insufficient_vertices",
        }

    centered = verts - np.mean(verts, axis=0)
    _, s, vt = np.linalg.svd(centered, full_matrices=False)
    axis_z = vt[0]
    axis_x = vt[1]

    axis_z_abs = round(float(abs(axis_z[2])), 4)
    elongation_ratio = round(float(s[0] / max(float(s[1]), 1e-6)), 3)
    transverse_ratio = round(float(s[1] / max(float(s[2]), 1e-6)), 3)
    # Angular offset between secondary PCA axis (in XY plane) and canonical +X anterior
    xy_norm = float(np.hypot(axis_x[0], axis_x[1]))
    if xy_norm > 1e-6:
        yaw_deg = float(np.degrees(np.arctan2(abs(axis_x[1]), abs(axis_x[0]))))
    else:
        yaw_deg = 90.0
    yaw_deg = round(yaw_deg, 1)

    warning_code: str | None = None
    confidence = "high"
    requires_anterior_check = False

    if axis_z_abs <= 0.90:
        confidence = "low"
        requires_anterior_check = True
        warning_code = "tilted_scanner_axis"
    elif elongation_ratio < 1.30:
        confidence = "low"
        requires_anterior_check = True
        warning_code = "ambiguous_pca_elongation"
    elif transverse_ratio < 1.12 or yaw_deg > 35.0:
        # Even when abs(axis_z[2]) > 0.9, circular symmetry or rotated table yaw can misplace +X anterior
        confidence = "medium"
        requires_anterior_check = True
        warning_code = "verify_anterior_plus_x_yaw"

    return {
        "confidence": confidence,
        "requires_anterior_check": requires_anterior_check,
        "axis_z_abs": axis_z_abs,
        "elongation_ratio": elongation_ratio,
        "transverse_ratio": transverse_ratio,
        "pca_yaw_offset_deg": yaw_deg,
        "warning_code": warning_code,
    }


def align_mesh_principal_axis(mesh: MeshData) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Align arbitrary scanner orientation so longitudinal limb axis lies along +Z starting at Z=0.

    Returns (aligned_vertices, rotation_3x3, translation_3).
    """
    verts = mesh.vertices
    centroid = np.mean(verts, axis=0)
    centered = verts - centroid
    _, _, vt = np.linalg.svd(centered, full_matrices=False)
    # Principal axis is vt[0]; keep +Z toward wider proximal half
    axis_z = vt[0]
    proj_z = centered @ axis_z
    lo_mask = proj_z < np.percentile(proj_z, 25)
    hi_mask = proj_z > np.percentile(proj_z, 75)
    r_lo = np.mean(np.linalg.norm(centered[lo_mask] - np.outer(proj_z[lo_mask], axis_z), axis=1)) if np.any(lo_mask) else 0.0
    r_hi = np.mean(np.linalg.norm(centered[hi_mask] - np.outer(proj_z[hi_mask], axis_z), axis=1)) if np.any(hi_mask) else 0.0
    if r_lo > r_hi:
        axis_z = -axis_z

    # If the scan is already roughly Z-up (within 25 deg), preserve X/Y anatomical directions cleanly
    if abs(axis_z[2]) > 0.9:
        rot = np.eye(3, dtype=np.float64)
        if axis_z[2] < 0:
            rot = np.diag([1.0, -1.0, -1.0])
    else:
        axis_x = vt[1]
        axis_y = np.cross(axis_z, axis_x)
        axis_y /= np.linalg.norm(axis_y) + 1e-12
        axis_x = np.cross(axis_y, axis_z)
        rot = np.vstack([axis_x, axis_y, axis_z])

    rotated = centered @ rot.T
    z_min = float(np.min(rotated[:, 2]))
    xy_distal = np.mean(rotated[rotated[:, 2] < z_min + 15.0, :2], axis=0) if len(rotated) else np.zeros(2)
    shift = np.array([xy_distal[0], xy_distal[1], z_min], dtype=np.float64)
    aligned = rotated - shift
    return aligned, rot, shift


def auto_estimate_landmarks(
    mesh: MeshData,
    amputation_level: Literal["tt", "tf"] = "tt",
    side: Literal["L", "R"] = "L",
) -> dict[str, list[float]]:
    """Estimate level-specific anatomical landmarks on the raw mesh surface."""
    work_mesh = mirror_mesh_lr(mesh) if side == "R" else mesh.copy()
    aligned_verts, _, _ = align_mesh_principal_axis(work_mesh)

    # Map back via KD-tree onto original (or canonical-aligned) coordinates cleanly
    # Actually we work directly in raw mesh coordinate space after rough orientation check:
    verts = work_mesh.vertices
    z_min = float(np.min(verts[:, 2]))
    z_max = float(np.max(verts[:, 2]))
    height = max(z_max - z_min, 1.0)
    # Check if raw mesh is already Z-aligned; if not, sample in aligned space and map to nearest original vertex
    is_z_aligned = (z_max - z_min) >= 0.7 * float(np.max(np.max(aligned_verts, axis=0) - np.min(aligned_verts, axis=0)))
    sample_verts = verts if is_z_aligned else aligned_verts
    sz_min = float(np.min(sample_verts[:, 2]))
    sz_max = float(np.max(sample_verts[:, 2]))
    s_height = max(sz_max - sz_min, 1.0)

    specs = get_landmark_specs(amputation_level)
    tree = cKDTree(sample_verts)
    landmarks: dict[str, list[float]] = {}

    for name, (z_frac, theta, _) in specs.items():
        if name == "Femur Axis Proximal":
            top_pts = sample_verts[sample_verts[:, 2] >= sz_min + 0.88 * s_height]
            pt = np.mean(top_pts, axis=0) if len(top_pts) else np.array([0.0, 0.0, sz_max])
            pt[2] = sz_min + z_frac * s_height
            _, idx = tree.query(pt)
            raw_pt = verts[int(idx)]
        elif z_frac == 0.0:
            idx = int(np.argmin(sample_verts[:, 2]))
            raw_pt = verts[idx]
        else:
            z_t = sz_min + z_frac * s_height
            approx = _sample_surface_at_cylindrical(sample_verts, z_t, theta, z_tol=0.06 * s_height)
            _, idx = tree.query(approx)
            raw_pt = verts[int(idx)]
        landmarks[name] = [round(float(raw_pt[0]), 2), round(float(raw_pt[1]), 2), round(float(raw_pt[2]), 2)]

    if side == "R":
        landmarks = mirror_landmarks_lr(landmarks)
    return landmarks


def get_canonical_reference_landmarks(
    amputation_level: Literal["tt", "tf"] = "tt",
    length_mm: float | None = None,
) -> dict[str, np.ndarray]:
    """Return canonical Left-limb anatomical landmark coordinates on the reference frame."""
    total_len = float(length_mm if length_mm is not None else (200.0 if amputation_level == "tt" else 270.0))
    specs = get_landmark_specs(amputation_level)
    ref: dict[str, np.ndarray] = {}
    r_nom = 46.0 if amputation_level == "tt" else 68.0
    for name, (z_frac, theta, _) in specs.items():
        if z_frac == 0.0:
            ref[name] = np.array([0.0, 0.0, 0.0], dtype=np.float64)
        elif name == "Femur Axis Proximal":
            ref[name] = np.array([0.0, 0.0, z_frac * total_len], dtype=np.float64)
        else:
            r = r_nom * (0.72 + 0.42 * z_frac)
            ref[name] = np.array([r * np.cos(theta), r * np.sin(theta), z_frac * total_len], dtype=np.float64)
    return ref
