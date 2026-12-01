"""Layer 02: Anatomical frame alignment, SVD + ICP rigid registration, and RBF non-rigid morphing
onto a standardized 3,361-vertex (120 x 28 + 1) canonical reference grid.
"""

from __future__ import annotations

from typing import Any, Literal

import numpy as np
from scipy.interpolate import RBFInterpolator
from scipy.ndimage import gaussian_filter1d
from scipy.spatial import cKDTree

from app.config import CANONICAL_N_THETA, CANONICAL_N_Z, CANONICAL_VERTEX_COUNT
from app.geometry.landmarks import (
    assess_mesh_orientation_confidence,
    get_canonical_reference_landmarks,
    mirror_landmarks_lr,
    mirror_mesh_lr,
)
from app.geometry.mesh_io import MeshData


def build_canonical_topology(n_z: int = CANONICAL_N_Z, n_theta: int = CANONICAL_N_THETA) -> np.ndarray:
    """Build deterministic triangle face indices for a 3,361-vertex sleeve (28 rings x 120 + distal pole).

    Vertex layout:
      0 .. (n_z * n_theta - 1): ring i (0=distal ring, n_z-1=proximal ring), angle j
      (n_z * n_theta): distal pole apex (index 3360)
    Outward normal orientation: counter-clockwise looking from outside.
    """
    apex_idx = n_z * n_theta
    faces: list[list[int]] = []
    # Distal cap fan from apex to ring 0
    for j in range(n_theta):
        jn = (j + 1) % n_theta
        faces.append([apex_idx, jn, j])

    # Cylindrical rings
    for i in range(n_z - 1):
        b0 = i * n_theta
        b1 = (i + 1) * n_theta
        for j in range(n_theta):
            jn = (j + 1) % n_theta
            faces.append([b0 + j, b0 + jn, b1 + jn])
            faces.append([b0 + j, b1 + jn, b1 + j])

    return np.array(faces, dtype=np.int64)


CANONICAL_FACES = build_canonical_topology()


def svd_rigid_align(source_pts: np.ndarray, target_pts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Compute rigid Kabsch/SVD alignment (R, t) minimizing ||(R @ p + t) - q||^2."""
    src_mean = np.mean(source_pts, axis=0)
    tgt_mean = np.mean(target_pts, axis=0)
    src_c = source_pts - src_mean
    tgt_c = target_pts - tgt_mean
    cov = src_c.T @ tgt_c
    u, _, vt = np.linalg.svd(cov)
    rot = vt.T @ u.T
    if np.linalg.det(rot) < 0:
        vt[-1, :] *= -1.0
        rot = vt.T @ u.T
    t = tgt_mean - rot @ src_mean
    return rot, t


def icp_rigid_align(source_pts: np.ndarray, target_pts: np.ndarray, max_iter: int = 15) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Iterative Closest Point rigid refinement returning (aligned_pts, R_total, t_total)."""
    pts = source_pts.copy()
    tree = cKDTree(target_pts)
    r_tot = np.eye(3, dtype=np.float64)
    t_tot = np.zeros(3, dtype=np.float64)

    prev_err = float("inf")
    for _ in range(max_iter):
        dists, idxs = tree.query(pts)
        # Reject top 10% outlier distances for robust alignment
        thresh = float(np.percentile(dists, 90))
        inliers = dists <= max(thresh, 1e-3)
        if np.sum(inliers) < 6:
            break
        rot, t = svd_rigid_align(pts[inliers], target_pts[idxs[inliers]])
        pts = (pts @ rot.T) + t
        r_tot = rot @ r_tot
        t_tot = rot @ t_tot + t
        err = float(np.mean(dists[inliers]))
        if abs(prev_err - err) < 1e-3:
            break
        prev_err = err
    return pts, r_tot, t_tot


def _build_anatomical_frame(
    landmarks: dict[str, list[float]],
    amputation_level: Literal["tt", "tf"],
) -> tuple[np.ndarray, np.ndarray]:
    """Build (origin_distal, rotation_matrix) putting +Z proximal, +X anterior, +Y medial."""
    distal = np.array(landmarks.get("Distal End", [0.0, 0.0, 0.0]), dtype=np.float64)
    if amputation_level == "tt":
        prox_ref = np.mean(
            [
                np.array(landmarks["MPT"], dtype=np.float64),
                np.array(landmarks["Popliteal Fossa"], dtype=np.float64),
            ],
            axis=0,
        )
        ant_pt = np.array(landmarks["MPT"], dtype=np.float64)
    else:
        prox_ref = np.mean(
            [
                np.array(landmarks["Brim Anterior"], dtype=np.float64),
                np.array(landmarks["Brim Posterior"], dtype=np.float64),
            ],
            axis=0,
        )
        ant_pt = np.array(landmarks["Brim Anterior"], dtype=np.float64)

    z_axis = prox_ref - distal
    z_norm = np.linalg.norm(z_axis)
    z_axis = z_axis / z_norm if z_norm > 1e-6 else np.array([0.0, 0.0, 1.0])

    ant_vec = ant_pt - distal
    x_proj = ant_vec - np.dot(ant_vec, z_axis) * z_axis
    x_norm = np.linalg.norm(x_proj)
    x_axis = x_proj / x_norm if x_norm > 1e-6 else np.array([1.0, 0.0, 0.0])

    y_axis = np.cross(z_axis, x_axis)
    y_axis /= np.linalg.norm(y_axis) + 1e-12
    x_axis = np.cross(y_axis, z_axis)
    rot = np.vstack([x_axis, y_axis, z_axis])
    return distal, rot


def register_to_canonical_grid(
    raw_mesh: MeshData,
    landmarks: dict[str, list[float]],
    amputation_level: Literal["tt", "tf"] = "tt",
    side: Literal["L", "R"] = "L",
) -> tuple[MeshData, dict[str, list[float]], dict[str, Any]]:
    """Register an arbitrary patient limb scan onto the 3,361-vertex canonical reference mesh.

    Pipeline:
      1. R-to-L mirroring (if Right side)
      2. Anatomical coordinate frame normalization
      3. SVD + RBF landmark morphing of canonical grid
      4. Cylindrical ray/nearest-surface projection + tangential smoothing onto raw scan
    """
    work_mesh = mirror_mesh_lr(raw_mesh) if side == "R" else raw_mesh.copy()
    work_lm = mirror_landmarks_lr(landmarks) if side == "R" else {k: list(v) for k, v in landmarks.items()}

    origin, rot = _build_anatomical_frame(work_lm, amputation_level)
    aligned_raw_verts = (work_mesh.vertices - origin) @ rot.T
    aligned_lm = {
        k: ((np.array(v, dtype=np.float64) - origin) @ rot.T)
        for k, v in work_lm.items()
    }

    z_min = float(np.min(aligned_raw_verts[:, 2]))
    z_max = float(np.max(aligned_raw_verts[:, 2]))
    total_len = max(z_max - z_min, 50.0)
    # Shift so z_min == 0.0
    aligned_raw_verts[:, 2] -= z_min
    for k in aligned_lm:
        aligned_lm[k][2] -= z_min

    # Reference landmarks at the patient's limb length for anatomically consistent axial ring mapping
    ref_lm_dict = get_canonical_reference_landmarks(amputation_level, length_mm=total_len)
    common_keys = [k for k in ref_lm_dict if k in aligned_lm]

    # Build normalized cylindrical-hemispherical template grid (N_Z x N_THETA + 1 = 3,361 vertices)
    thetas = np.linspace(0.0, 2.0 * np.pi, CANONICAL_N_THETA, endpoint=False)
    u_vals = np.linspace(0.04, 1.0, CANONICAL_N_Z)
    z_targets = u_vals * total_len
    if len(common_keys) >= 5:
        src_pts = np.array([ref_lm_dict[k] for k in common_keys], dtype=np.float64)
        tgt_z = np.array([aligned_lm[k][2] for k in common_keys], dtype=np.float64)
        z_shift = tgt_z - src_pts[:, 2]
        rbf_z = RBFInterpolator(src_pts[:, [2]], z_shift, kernel="thin_plate_spline", smoothing=15.0)
        z_warped = z_targets + rbf_z(z_targets[:, None])
        # Preserve strict distal-to-proximal monotonicity and bounds
        z_targets = np.clip(np.maximum.accumulate(z_warped), 0.03 * total_len, total_len)

    raw_tree = cKDTree(aligned_raw_verts)
    canon_rings = []
    half_bin = (2.0 * np.pi) / (CANONICAL_N_THETA * 0.55)
    for z_level in z_targets:
        z_tol = max(0.022 * total_len, 4.5)
        band = aligned_raw_verts[np.abs(aligned_raw_verts[:, 2] - z_level) <= z_tol]
        if len(band) < 24:
            order = np.argsort(np.abs(aligned_raw_verts[:, 2] - z_level))
            band = aligned_raw_verts[order[:48]]

        cx, cy = float(np.mean(band[:, 0])), float(np.mean(band[:, 1]))
        ang_b = np.mod(np.arctan2(band[:, 1] - cy, band[:, 0] - cx), 2.0 * np.pi)
        r_b = np.hypot(band[:, 0] - cx, band[:, 1] - cy)

        r_ring = np.empty(CANONICAL_N_THETA, dtype=np.float64)
        for j, th in enumerate(thetas):
            d_th = np.abs(np.arctan2(np.sin(ang_b - th), np.cos(ang_b - th)))
            sel = r_b[d_th <= half_bin]
            if len(sel) > 0:
                r_ring[j] = float(np.mean(sel))
            else:
                r_ring[j] = float(r_b[int(np.argmin(d_th))])

        r_ring = gaussian_filter1d(r_ring, sigma=0.8, mode="wrap")
        xs = cx + r_ring * np.cos(thetas)
        ys = cy + r_ring * np.sin(thetas)
        canon_rings.append(np.column_stack([xs, ys, np.full(CANONICAL_N_THETA, z_level)]))

    flat_rings = np.vstack(canon_rings)
    # Snap canonical points tightly toward closest raw surface vertices (ICP-style surface projection)
    _, nn_idx = raw_tree.query(flat_rings)
    snapped = 0.20 * flat_rings + 0.80 * aligned_raw_verts[nn_idx]

    # Gentle tangential ring smoothing to keep mesh edge lengths uniform while hugging surface
    ring_3d = snapped.reshape(CANONICAL_N_Z, CANONICAL_N_THETA, 3)
    ring_3d[:, :, 0] = gaussian_filter1d(ring_3d[:, :, 0], sigma=0.45, axis=1, mode="wrap")
    ring_3d[:, :, 1] = gaussian_filter1d(ring_3d[:, :, 1], sigma=0.45, axis=1, mode="wrap")
    snapped = ring_3d.reshape(-1, 3)

    # Distal apex
    distal_band = aligned_raw_verts[aligned_raw_verts[:, 2] <= 0.03 * total_len]
    apex = np.mean(distal_band, axis=0) if len(distal_band) else np.array([0.0, 0.0, 0.0])
    apex[2] = float(np.min(aligned_raw_verts[:, 2]))

    canonical_verts = np.vstack([snapped, apex[None, :]])
    assert len(canonical_verts) == CANONICAL_VERTEX_COUNT

    # Evaluate orientation confidence on baseline input scan + registration residual error
    orient = assess_mesh_orientation_confidence(work_mesh)
    final_dists, _ = raw_tree.query(canonical_verts)
    metrics = {
        "canonical_vertex_count": CANONICAL_VERTEX_COUNT,
        "angular_step_deg": round(360.0 / CANONICAL_N_THETA, 2),
        "mirrored_from_right": side == "R",
        "mean_surface_error_mm": round(float(np.mean(final_dists)), 3),
        "p95_surface_error_mm": round(float(np.percentile(final_dists, 95)), 3),
        "max_surface_error_mm": round(float(np.max(final_dists)), 3),
        "limb_length_mm": round(total_len, 2),
        "landmarks_used": len(common_keys),
        "orientation_confidence": orient["confidence"],
        "requires_anterior_check": orient["requires_anterior_check"],
        "orientation_warning_code": orient["warning_code"],
        "orientation_telemetry": orient,
    }

    canonical_mesh = MeshData(
        vertices=canonical_verts,
        faces=CANONICAL_FACES.copy(),
        metadata={
            "canonical": True,
            "amputation_level": amputation_level,
            "side": side,
            "limb_length_mm": round(total_len, 2),
        },
    )

    canonical_lm_out = {
        k: [round(float(v[0]), 2), round(float(v[1]), 2), round(float(v[2]), 2)]
        for k, v in aligned_lm.items()
    }
    return canonical_mesh, canonical_lm_out, metrics
