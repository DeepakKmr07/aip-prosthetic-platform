"""Mesh topological inspection, healing, orientation verification, and slice metrology."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

import numpy as np

from app.geometry.mesh_io import MeshData, weld_vertices


def _edge_counts(faces: np.ndarray) -> dict[tuple[int, int], int]:
    counts: dict[tuple[int, int], int] = defaultdict(int)
    for f in faces:
        a, b, c = int(f[0]), int(f[1]), int(f[2])
        for u, v in ((a, b), (b, c), (c, a)):
            key = (u, v) if u < v else (v, u)
            counts[key] += 1
    return counts


def compute_signed_volume_mm3(vertices: np.ndarray, faces: np.ndarray) -> float:
    """Compute signed volume using divergence theorem (positive means outward normals)."""
    if len(faces) == 0:
        return 0.0
    v0 = vertices[faces[:, 0]]
    v1 = vertices[faces[:, 1]]
    v2 = vertices[faces[:, 2]]
    return float(np.sum(np.einsum("ij,ij->i", v0, np.cross(v1, v2))) / 6.0)


def compute_surface_area_mm2(vertices: np.ndarray, faces: np.ndarray) -> float:
    if len(faces) == 0:
        return 0.0
    v0 = vertices[faces[:, 0]]
    v1 = vertices[faces[:, 1]]
    v2 = vertices[faces[:, 2]]
    return float(0.5 * np.sum(np.linalg.norm(np.cross(v1 - v0, v2 - v0), axis=1)))


def inspect_mesh(mesh: MeshData) -> dict[str, Any]:
    """Compute watertightness, manifoldness, bounding box, and clinical QA report."""
    verts = mesh.vertices
    faces = mesh.faces
    if len(verts) == 0 or len(faces) == 0:
        return {
            "vertex_count": 0,
            "face_count": 0,
            "is_watertight": False,
            "boundary_edges": 0,
            "non_manifold_edges": 0,
            "degenerate_faces": 0,
            "volume_ml": 0.0,
            "surface_area_cm2": 0.0,
            "bbox": {"min": [0, 0, 0], "max": [0, 0, 0], "extents_mm": [0, 0, 0]},
            "warnings": ["Empty mesh geometry"],
        }

    counts = _edge_counts(faces)
    boundary_edges = sum(1 for c in counts.values() if c == 1)
    non_manifold_edges = sum(1 for c in counts.values() if c > 2)

    v0 = verts[faces[:, 0]]
    v1 = verts[faces[:, 1]]
    v2 = verts[faces[:, 2]]
    areas = 0.5 * np.linalg.norm(np.cross(v1 - v0, v2 - v0), axis=1)
    degenerate_faces = int(np.sum(areas < 1e-8))

    bmin = np.min(verts, axis=0)
    bmax = np.max(verts, axis=0)
    extents = bmax - bmin
    signed_vol_mm3 = compute_signed_volume_mm3(verts, faces)
    area_mm2 = float(np.sum(areas))

    warnings: list[str] = []
    if float(np.max(extents)) < 2.0:
        warnings.append("Mesh extents < 2.0; scan appears to be in meters instead of millimeters.")
    if boundary_edges > 0:
        warnings.append(f"Open mesh with {boundary_edges} boundary edge(s); proximal cap/healing recommended.")
    if non_manifold_edges > 0:
        warnings.append(f"Detected {non_manifold_edges} non-manifold edge(s).")
    if signed_vol_mm3 < 0:
        warnings.append("Inverted triangle winding detected (negative signed volume).")

    is_watertight = boundary_edges == 0 and non_manifold_edges == 0 and len(faces) > 0
    return {
        "vertex_count": int(len(verts)),
        "face_count": int(len(faces)),
        "is_watertight": bool(is_watertight),
        "boundary_edges": int(boundary_edges),
        "non_manifold_edges": int(non_manifold_edges),
        "degenerate_faces": degenerate_faces,
        "volume_ml": round(abs(signed_vol_mm3) / 1000.0, 2),
        "signed_volume_ml": round(signed_vol_mm3 / 1000.0, 2),
        "surface_area_cm2": round(area_mm2 / 100.0, 2),
        "bbox": {
            "min": [round(float(x), 2) for x in bmin],
            "max": [round(float(x), 2) for x in bmax],
            "extents_mm": [round(float(x), 2) for x in extents],
        },
        "warnings": warnings,
    }


def _extract_boundary_loops(faces: np.ndarray) -> list[list[int]]:
    """Trace directed boundary loops around open holes."""
    directed_counts: dict[tuple[int, int], int] = defaultdict(int)
    for f in faces:
        a, b, c = int(f[0]), int(f[1]), int(f[2])
        directed_counts[(a, b)] += 1
        directed_counts[(b, c)] += 1
        directed_counts[(c, a)] += 1

    boundary_next: dict[int, list[int]] = defaultdict(list)
    for (u, v), cnt in directed_counts.items():
        if directed_counts.get((v, u), 0) == 0 and cnt == 1:
            # Hole boundary traverses in opposite direction (v -> u) to maintain winding
            boundary_next[v].append(u)

    loops: list[list[int]] = []
    visited: set[tuple[int, int]] = set()
    for start, targets in list(boundary_next.items()):
        for nxt in targets:
            if (start, nxt) in visited:
                continue
            loop = [start, nxt]
            visited.add((start, nxt))
            curr = nxt
            for _ in range(len(directed_counts) + 5):
                candidates = [t for t in boundary_next.get(curr, []) if (curr, t) not in visited]
                if not candidates:
                    break
                step = candidates[0]
                visited.add((curr, step))
                if step == start:
                    break
                loop.append(step)
                curr = step
            if len(loop) >= 3:
                loops.append(loop)
    return loops


def repair_mesh(mesh: MeshData, auto_scale_meters: bool = True, cap_holes: bool = True) -> tuple[MeshData, dict[str, Any]]:
    """Clean, weld, scale to mm if needed, cap open boundary loops, and fix normal winding."""
    verts = mesh.vertices.copy()
    faces = mesh.faces.copy()
    actions: list[str] = []

    valid_v = np.all(np.isfinite(verts), axis=1)
    if not np.all(valid_v):
        old_to_new = np.full(len(verts), -1, dtype=np.int64)
        old_to_new[valid_v] = np.arange(np.sum(valid_v))
        verts = verts[valid_v]
        keep_f = np.all(old_to_new[faces] >= 0, axis=1)
        faces = old_to_new[faces[keep_f]]
        actions.append("Removed non-finite vertices")

    extents = np.max(verts, axis=0) - np.min(verts, axis=0) if len(verts) else np.zeros(3)
    if auto_scale_meters and len(verts) > 0 and float(np.max(extents)) < 2.0:
        verts *= 1000.0
        actions.append("Scaled mesh units from meters to millimeters (x1000)")

    verts, faces = weld_vertices(verts, faces, tol=1e-4)

    # Filter degenerate faces
    v0 = verts[faces[:, 0]]
    v1 = verts[faces[:, 1]]
    v2 = verts[faces[:, 2]]
    areas = 0.5 * np.linalg.norm(np.cross(v1 - v0, v2 - v0), axis=1)
    if np.any(areas < 1e-8):
        faces = faces[areas >= 1e-8]
        actions.append("Removed degenerate zero-area triangles")

    # Remove unused vertices
    used_idx, inverse = np.unique(faces.ravel(), return_inverse=True)
    if len(used_idx) < len(verts):
        verts = verts[used_idx]
        faces = inverse.reshape(-1, 3)
        actions.append("Compacted unreferenced vertices")

    # Close open boundary loops (e.g. open proximal rim of raw limb scan)
    if cap_holes:
        loops = _extract_boundary_loops(faces)
        if loops:
            extra_verts: list[np.ndarray] = []
            extra_faces: list[list[int]] = []
            base_idx = len(verts)
            for loop in loops:
                center = np.mean(verts[np.array(loop)], axis=0)
                c_idx = base_idx + len(extra_verts)
                extra_verts.append(center)
                for k in range(len(loop)):
                    u = loop[k]
                    v = loop[(k + 1) % len(loop)]
                    extra_faces.append([u, v, c_idx])
            if extra_verts:
                verts = np.vstack([verts, np.array(extra_verts, dtype=np.float64)])
                faces = np.vstack([faces, np.array(extra_faces, dtype=np.int64)])
                actions.append(f"Capped {len(loops)} open boundary loop(s)")

    # Ensure positive outward winding
    if compute_signed_volume_mm3(verts, faces) < 0:
        faces = faces[:, [0, 2, 1]]
        actions.append("Flipped triangle winding for positive outward volume")

    repaired = MeshData(vertices=verts, faces=faces, metadata={**mesh.metadata, "repair_actions": actions})
    report = inspect_mesh(repaired)
    report["repair_actions"] = actions
    return repaired, report


def compute_slice_profile(mesh: MeshData, n_slices: int = 16) -> list[dict[str, float]]:
    """Compute cross-sectional perimeter (mm) and area (mm^2) slices along Z axis."""
    verts = mesh.vertices
    faces = mesh.faces
    z_min = float(np.min(verts[:, 2]))
    z_max = float(np.max(verts[:, 2]))
    if z_max - z_min < 10.0:
        return []

    z_levels = np.linspace(z_min + 0.08 * (z_max - z_min), z_max - 0.05 * (z_max - z_min), n_slices)
    profile: list[dict[str, float]] = []

    v0 = verts[faces[:, 0]]
    v1 = verts[faces[:, 1]]
    v2 = verts[faces[:, 2]]
    tri_zmin = np.minimum(np.minimum(v0[:, 2], v1[:, 2]), v2[:, 2])
    tri_zmax = np.maximum(np.maximum(v0[:, 2], v1[:, 2]), v2[:, 2])

    for z_val in z_levels:
        mask = (tri_zmin <= z_val) & (tri_zmax >= z_val)
        pts_2d: list[np.ndarray] = []
        for f_idx in np.where(mask)[0]:
            tri = [v0[f_idx], v1[f_idx], v2[f_idx]]
            for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
                za, zb = a[2], b[2]
                if (za <= z_val <= zb or zb <= z_val <= za) and abs(zb - za) > 1e-8:
                    t = (z_val - za) / (zb - za)
                    if 0.0 <= t <= 1.0:
                        p = a + t * (b - a)
                        pts_2d.append(p[:2])
        if len(pts_2d) < 6:
            continue
        arr = np.array(pts_2d, dtype=np.float64)
        cx, cy = np.mean(arr[:, 0]), np.mean(arr[:, 1])
        ang = np.arctan2(arr[:, 1] - cy, arr[:, 0] - cx)
        order = np.argsort(ang)
        ordered = arr[order]
        # Downsample near-duplicate intersection points by angular binning (36 bins = 10 deg)
        bins = np.linspace(-np.pi, np.pi, 37)
        ring_pts = []
        for b_i in range(36):
            b_mask = (ang >= bins[b_i]) & (ang < bins[b_i + 1])
            if np.any(b_mask):
                ring_pts.append(np.mean(arr[b_mask], axis=0))
        if len(ring_pts) < 8:
            ring_pts = ordered.tolist()
        poly = np.array(ring_pts, dtype=np.float64)
        nxt = np.roll(poly, -1, axis=0)
        perimeter = float(np.sum(np.linalg.norm(nxt - poly, axis=1)))
        area = float(0.5 * abs(np.sum(poly[:, 0] * nxt[:, 1] - nxt[:, 0] * poly[:, 1])))
        profile.append(
            {
                "z_mm": round(float(z_val), 2),
                "z_norm": round(float((z_val - z_min) / (z_max - z_min)), 3),
                "perimeter_mm": round(perimeter, 2),
                "area_cm2": round(area / 100.0, 2),
            }
        )
    return profile
