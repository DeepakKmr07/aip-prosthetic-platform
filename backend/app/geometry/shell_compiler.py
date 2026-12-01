"""Layer 05: ISO 10328 structural pre-flight validator and watertight 3D socket shell compiler."""

from __future__ import annotations

from typing import Any, Literal

import numpy as np

from app.config import (
    CANONICAL_N_THETA,
    CANONICAL_N_Z,
    ISO_P_CLASSES,
    MATERIAL_PROFILES,
    PYRAMID_BOLT_CIRCLE_MM,
    PYRAMID_SQUARE_SPACING_MM,
)
from app.geometry.landmarks import mirror_mesh_lr
from app.geometry.mesh_io import MeshData, compute_vertex_normals
from app.geometry.mesh_repair import inspect_mesh
from app.geometry.rectification import apply_alignment_to_verts, evaluate_trimline_heights, unalign_vertices
from app.i18n import MATERIAL_IT, normalize_lang


def evaluate_iso10328_guardrails(
    material_id: str,
    wall_thickness_mm: float,
    distal_boss_enabled: bool,
    adjustable_panel_enabled: bool,
    panel_min_stop_mm: float,
    panel_max_stop_mm: float,
    clinician_signoff: bool,
    landmarks_verified: bool,
    weight_kg: float,
    iso_p_class: str,
    lang: str = "en",
) -> dict[str, Any]:
    """Evaluate mandatory structural & EU MDR pre-flight checks before unlocking STL/3MF export."""
    loc = normalize_lang(lang)
    profile = MATERIAL_PROFILES.get(material_id)
    if profile is None:
        return {
            "passed": False,
            "issues": [
                f"Profilo materiale sconosciuto: {material_id}" if loc == "it" else f"Unknown manufacturing material profile: {material_id}"
            ],
            "iso_note": "",
        }

    mat_name = MATERIAL_IT[material_id]["name"] if (loc == "it" and material_id in MATERIAL_IT) else profile.name
    iso_note = MATERIAL_IT[material_id]["iso_note"] if (loc == "it" and material_id in MATERIAL_IT) else profile.iso_note

    issues: list[str] = []
    if not profile.is_positive_mold and wall_thickness_mm < profile.min_wall_mm:
        issues.append(
            f"Lo spessore parete ({wall_thickness_mm:.1f} mm) è inferiore al minimo ISO 10328 di {profile.min_wall_mm:.1f} mm per {mat_name}."
            if loc == "it"
            else f"Wall thickness ({wall_thickness_mm:.1f} mm) is below the {profile.min_wall_mm:.1f} mm ISO 10328 minimum for {profile.name}."
        )
    if profile.requires_distal_boss and not distal_boss_enabled:
        issues.append(
            "Manca la boccola piramidale distale raccordata e i canali di rinforzo dove si concentrano i momenti flettenti ISO 10328."
            if loc == "it"
            else "Missing filleted distal pyramid boss & reinforcement channels where ISO 10328 bending moments peak."
        )
    if adjustable_panel_enabled:
        if panel_min_stop_mm < 0.0 or panel_max_stop_mm <= panel_min_stop_mm:
            issues.append(
                "I finecorsa geometrici del pannello regolabile devono soddisfare 0 <= min_stop < max_stop."
                if loc == "it"
                else "Adjustable panel geometric travel stops must satisfy 0 <= min_stop < max_stop."
            )
        if panel_max_stop_mm > 15.0:
            issues.append(
                "Il finecorsa massimo del pannello regolabile supera il limite di sicurezza di 15 mm contro ischemia tissutale."
                if loc == "it"
                else "Adjustable panel travel stop exceeds 15 mm safety cap against tissue ischemia."
            )
    if not landmarks_verified:
        issues.append(
            "I reperi anatomici e la registrazione canonica non sono ancora stati verificati dal clinico."
            if loc == "it"
            else "Anatomical landmarks & canonical registration have not been verified by a clinician."
        )
    if not clinician_signoff:
        issues.append(
            "Manca la firma obbligatoria del Tecnico Ortopedico abilitato su bordi, reperi e classe di carico."
            if loc == "it"
            else "Mandatory licensed clinician brim, alignment & prescription sign-off is incomplete."
        )

    p_info = ISO_P_CLASSES.get(iso_p_class, ISO_P_CLASSES["P4"])
    if weight_kg > p_info["max_kg"] and iso_p_class != "P6":
        issues.append(
            f"Il peso del paziente ({weight_kg:.1f} kg) supera la classe di carico distale {p_info['label']}."
            if loc == "it"
            else f"Patient weight ({weight_kg:.1f} kg) exceeds {p_info['label']} distal load rating."
        )

    return {
        "passed": len(issues) == 0,
        "issues": issues,
        "material_name": mat_name,
        "min_wall_mm": profile.min_wall_mm,
        "is_positive_mold": profile.is_positive_mold,
        "iso_p_class": iso_p_class,
        "iso_note": iso_note,
    }


def _resample_canonical_to_trimline(
    final_rp: MeshData,
    trimline_params: dict[str, float],
) -> tuple[np.ndarray, np.ndarray]:
    """Resample the 28-ring canonical grid so the top ring traces the smooth spline brim trimline."""
    verts = unalign_vertices(final_rp.vertices, final_rp.metadata.get("alignment_params"))
    if len(verts) != CANONICAL_N_Z * CANONICAL_N_THETA + 1:
        raise ValueError("Socket compiler expects a canonical 3,361-vertex Rectified Positive mesh.")

    rings = verts[:-1].reshape(CANONICAL_N_Z, CANONICAL_N_THETA, 3).copy()
    apex = verts[-1].copy()

    z_min = float(apex[2])
    z_max = float(np.max(rings[-1, :, 2]))
    trim_z = evaluate_trimline_heights(trimline_params, z_min, z_max, CANONICAL_N_THETA)

    # Interpolate each angular meridian from ring 0..n_z-1 up to trim_z[j]
    res_rings = np.zeros_like(rings)
    for j in range(CANONICAL_N_THETA):
        col = rings[:, j, :]
        zs = col[:, 2]
        z_lo = float(zs[0])
        z_hi = float(np.clip(trim_z[j], z_lo + 25.0, float(zs[-1])))
        target_zs = np.linspace(z_lo, z_hi, CANONICAL_N_Z)
        res_rings[:, j, 0] = np.interp(target_zs, zs, col[:, 0])
        res_rings[:, j, 1] = np.interp(target_zs, zs, col[:, 1])
        res_rings[:, j, 2] = target_zs

    return res_rings, apex


def compile_socket_shell(
    final_rp: MeshData,
    trimline_params: dict[str, float],
    material_id: str,
    wall_thickness_mm: float,
    distal_boss_enabled: bool = True,
    adjustable_panel_enabled: bool = False,
    iso_p_class: str = "P4",
    side: Literal["L", "R"] = "L",
) -> tuple[MeshData, dict[str, Any]]:
    """Compile a 100% watertight, manifold 3D socket shell (or CNC positive mold) from Final RP.

    For 3D-printed sockets:
      - Trims proximal brim along smooth spline curve
      - Extrudes watertight inner wall -> beveled proximal brim lip -> outer structural wall
      - Adds 4 longitudinal distal reinforcement ribs (T-slot support) & filleted distal pyramid boss
      - Optionally adds adjustable panel relief lugs/travel stops on outer wall
      - Mirrors back to Right side if patient side == 'R'
    For CNC carve mode:
      - Exports watertight closed positive mold with proximal holding mandrel cap
    """
    profile = MATERIAL_PROFILES[material_id]
    rings, apex = _resample_canonical_to_trimline(final_rp, trimline_params)

    if profile.is_positive_mold:
        # Close proximal top cleanly + add 35 mm CNC mandrel extension
        top_ring = rings[-1].copy()
        top_center = np.mean(top_ring, axis=0)
        mandrel_ring = top_ring * 0.55 + top_center * 0.45
        mandrel_ring[:, 2] += 32.0
        mandrel_cap = np.mean(mandrel_ring, axis=0)

        all_rings = np.vstack([rings, mandrel_ring[None, :, :]])
        n_r = len(all_rings)
        verts = np.vstack([all_rings.reshape(-1, 3), apex[None, :], mandrel_cap[None, :]])
        apex_idx = n_r * CANONICAL_N_THETA
        cap_idx = apex_idx + 1

        faces: list[list[int]] = []
        for j in range(CANONICAL_N_THETA):
            jn = (j + 1) % CANONICAL_N_THETA
            faces.append([apex_idx, jn, j])
        for i in range(n_r - 1):
            b0 = i * CANONICAL_N_THETA
            b1 = (i + 1) * CANONICAL_N_THETA
            for j in range(CANONICAL_N_THETA):
                jn = (j + 1) % CANONICAL_N_THETA
                faces.append([b0 + j, b0 + jn, b1 + jn])
                faces.append([b0 + j, b1 + jn, b1 + j])
        tb = (n_r - 1) * CANONICAL_N_THETA
        for j in range(CANONICAL_N_THETA):
            jn = (j + 1) % CANONICAL_N_THETA
            faces.append([tb + j, tb + jn, cap_idx])

        out_mesh = MeshData(
            vertices=verts,
            faces=np.array(faces, dtype=np.int64),
            metadata={"compiled_mode": "cnc_positive_mold"},
        )
        if side == "R":
            out_mesh = mirror_mesh_lr(out_mesh)
        return out_mesh, inspect_mesh(out_mesh)

    # ---- Watertight Double-Walled Socket Shell Construction ----
    n_z = CANONICAL_N_Z
    n_t = CANONICAL_N_THETA
    thetas = np.linspace(0.0, 2.0 * np.pi, n_t, endpoint=False)
    p_spec = ISO_P_CLASSES.get(iso_p_class, ISO_P_CLASSES["P4"])
    boss_radius = float(p_spec["boss_radius_mm"])
    rib_amp = float(p_spec["rib_height_mm"])

    # Compute smooth outward normals on inner surface
    inner_verts = np.vstack([rings.reshape(-1, 3), apex[None, :]])
    inner_faces_base = final_rp.faces
    inner_normals = compute_vertex_normals(inner_verts, inner_faces_base)
    ring_normals = inner_normals[:-1].reshape(n_z, n_t, 3)

    # Construct outer rings by offsetting along outward normals with distal taper + reinforcement features
    outer_rings = np.zeros_like(rings)
    for i in range(n_z):
        u = i / (n_z - 1)
        # Distal third gets extra wall thickness taper (+2.4 mm) for ISO 10328 bending moment & pyramid fillet transition
        distal_reinforce = 2.4 * (max(0.0, 1.0 - u / 0.38) ** 1.35) if distal_boss_enabled else 0.0
        # 4 longitudinal reinforcement channels/ribs in distal half
        ribs = rib_amp * np.maximum(0.0, np.cos(4.0 * thetas)) * max(0.0, 1.0 - u / 0.52) if distal_boss_enabled else 0.0
        # Optional adjustable panel outer stop lugs (anterior-lateral quadrant)
        panel_lugs = 0.0
        if adjustable_panel_enabled and 0.35 <= u <= 0.80:
            ang_dist = np.abs(np.arctan2(np.sin(thetas - (-0.65)), np.cos(thetas - (-0.65))))
            panel_lugs = 2.2 * np.exp(-0.5 * (ang_dist / 0.25) ** 2) * np.sin(np.pi * (u - 0.35) / 0.45)

        t_local = wall_thickness_mm + distal_reinforce + ribs + panel_lugs
        outer_rings[i] = rings[i] + t_local[:, None] * ring_normals[i]

        # Enforce minimum distal boss collar radius on bottom 3 rings so boss blends without self-intersection
        if distal_boss_enabled and i <= 3:
            cx, cy = float(np.mean(outer_rings[i, :, 0])), float(np.mean(outer_rings[i, :, 1]))
            dx = outer_rings[i, :, 0] - cx
            dy = outer_rings[i, :, 1] - cy
            rad = np.hypot(dx, dy)
            min_r = boss_radius + 4.0 * (3 - i) * 0.4
            blend = np.maximum(rad, min_r * (1.0 - 0.12 * i))
            scale = np.where(rad > 1e-5, blend / np.where(rad > 1e-5, rad, 1.0), 1.0)
            outer_rings[i, :, 0] = cx + dx * scale
            outer_rings[i, :, 1] = cy + dy * scale

    # Rounded proximal brim bevel ring (smooth half-circle bridge between inner top and outer top)
    in_top = rings[-1]
    out_top = outer_rings[-1]
    brim_mid = 0.5 * (in_top + out_top)
    brim_mid[:, 2] += 0.45 * wall_thickness_mm

    # Distal outer boss / flat 4-hole titanium pyramid mounting plateau with fillet transition
    dist_center = np.array([float(np.mean(outer_rings[0, :, 0])), float(np.mean(outer_rings[0, :, 1])), float(apex[2])], dtype=np.float64)
    boss_z = float(apex[2]) - (wall_thickness_mm + (8.0 if distal_boss_enabled else 2.0))
    boss_ring = np.column_stack(
        [
            dist_center[0] + boss_radius * np.cos(thetas),
            dist_center[1] + boss_radius * np.sin(thetas),
            np.full(n_t, boss_z),
        ]
    )

    distal_rings: list[np.ndarray] = []
    if distal_boss_enabled:
        r0_mean = float(np.mean(np.hypot(outer_rings[0, :, 0] - dist_center[0], outer_rings[0, :, 1] - dist_center[1])))
        fillet_r = max(boss_radius + 4.5, 0.55 * r0_mean + 0.45 * boss_radius)
        fillet_z = float(np.mean(outer_rings[0, :, 2])) * 0.35 + boss_z * 0.65
        boss_fillet_ring = np.column_stack(
            [
                dist_center[0] + fillet_r * np.cos(thetas),
                dist_center[1] + fillet_r * np.sin(thetas),
                np.full(n_t, fillet_z),
            ]
        )
        bolt_radius = min(PYRAMID_BOLT_CIRCLE_MM * 0.5, max(12.0, boss_radius - 3.5))
        bolt_seat_z = boss_z - 0.6 + 0.35 * np.cos(4.0 * (thetas - np.pi / 4.0))
        bolt_seat_ring = np.column_stack(
            [
                dist_center[0] + bolt_radius * np.cos(thetas),
                dist_center[1] + bolt_radius * np.sin(thetas),
                bolt_seat_z,
            ]
        )
        distal_rings = [boss_fillet_ring, boss_ring, bolt_seat_ring]
        outer_apex_z = boss_z - 0.6
    else:
        distal_rings = [boss_ring]
        outer_apex_z = boss_z

    outer_apex = np.array([dist_center[0], dist_center[1], outer_apex_z], dtype=np.float64)

    profile_rings = [rings[i] for i in range(n_z)] + [brim_mid] + [outer_rings[i] for i in range(n_z - 1, -1, -1)] + distal_rings
    n_prof = len(profile_rings)

    verts_list = [r for r in profile_rings]
    all_verts = np.vstack(verts_list + [apex[None, :], outer_apex[None, :]])
    inner_apex_idx = n_prof * n_t
    outer_apex_idx = inner_apex_idx + 1

    # Notice: traversing profile_rings 0 -> n_prof-1 goes UP inside, OVER brim, DOWN outside, TO outer boss!
    # For outward normals on the solid material:
    #   - Going UP inside (inner wall faces INWARD toward limb axis): winding must flip relative to outer wall!
    # Let's use unified directed meridian quads:
    # At ring 0 (inner distal), normal should point INWARD (toward +Z / axis), whereas at outer rings normal points OUTWARD!
    # Because the closed 2D cross-section loop moves (+Z inside -> +R brim -> -Z outside -> -R bottom),
    # moving along (+profile_idx, +theta) has outward normal equal to (tangent_theta x tangent_profile) OR (tangent_profile x tangent_theta).
    # Let's check orientation at outer wall (where profile increases in -Z direction):
    #   tangent_profile = (0, 0, -1), tangent_theta = (-sin, cos, 0).
    #   tangent_theta x tangent_profile = (-cos, -sin, 0) [INWARD]
    #   tangent_profile x tangent_theta = (+cos, +sin, 0) [OUTWARD!]
    # Check inner wall (where profile increases in +Z direction):
    #   tangent_profile = (0, 0, +1), tangent_theta = (-sin, cos, 0).
    #   tangent_profile x tangent_theta = (-cos, -sin, 0) [INWARD toward limb axis = OUTWARD from solid wall!]
    # YES! (tangent_profile x tangent_theta) points OUTWARD from the solid socket wall at EVERY SINGLE RING!
    shell_faces: list[list[int]] = []

    # Inner apex cap (at profile ring 0, normal points +Z into cavity = away from solid bottom!)
    #Wait: inner apex connects to ring 0 (increasing profile moves upward -> +R, +Z).
    # With (b0+j, b0+jn, inner_apex_idx): tangent_theta x (apex - ring0) -> points -Z (into solid) -> wait:
    # Let's check with right-hand rule at ring 0 (z >= apex_z):
    #   v0 = inner_apex (0,0,0), v1 = ring0[0] (R,0,z), v2 = ring0[1] (R cos d, R sin d, z).
    #   (v1 - v0) x (v2 - v0) = (R, 0, z) x (R, R d, z) = (0 - R*z*d, ..., +R^2*d) -> +Z (into cavity = away from solid)!
    for j in range(n_t):
        jn = (j + 1) % n_t
        shell_faces.append([inner_apex_idx, j, jn])

    # Quad strips along continuous closed profile
    for i in range(n_prof - 1):
        b0 = i * n_t
        b1 = (i + 1) * n_t
        for j in range(n_t):
            jn = (j + 1) % n_t
            # (b0+j) -> (b1+j) is +profile; (b0+j) -> (b0+jn) is +theta
            # (v(b1+j)-v(b0+j)) x (v(b0+jn)-v(b0+j)) = tangent_profile x tangent_theta = OUTWARD!
            shell_faces.append([b0 + j, b1 + j, b1 + jn])
            shell_faces.append([b0 + j, b1 + jn, b0 + jn])

    # Outer apex cap (bottom of boss_ring = last ring index n_prof - 1, normal must point -Z downward away from solid)
    last_b = (n_prof - 1) * n_t
    for j in range(n_t):
        jn = (j + 1) % n_t
        shell_faces.append([outer_apex_idx, last_b + jn, last_b + j])

    align = final_rp.metadata.get("alignment_params")
    if align:
        all_verts = apply_alignment_to_verts(all_verts, align, float(apex[2]))

    compiled = MeshData(
        vertices=all_verts,
        faces=np.array(shell_faces, dtype=np.int64),
        metadata={
            "compiled_mode": "watertight_socket_shell",
            "material_id": material_id,
            "wall_thickness_mm": wall_thickness_mm,
            "distal_boss_enabled": distal_boss_enabled,
            "adjustable_panel_enabled": adjustable_panel_enabled,
        },
    )

    if side == "R":
        compiled = mirror_mesh_lr(compiled)

    qa = inspect_mesh(compiled)
    # Double-check signed volume orientation safety
    if qa.get("signed_volume_ml", 0.0) < 0:
        compiled.faces = compiled.faces[:, [0, 2, 1]]
        qa = inspect_mesh(compiled)

    qa["hardware_interface"] = (
        {
            "bolt_pattern": f"4-hole M6 Pyramid Adapter ({PYRAMID_BOLT_CIRCLE_MM:.0f} mm BCD / {PYRAMID_SQUARE_SPACING_MM:.1f} mm square)",
            "bolt_circle_mm": PYRAMID_BOLT_CIRCLE_MM,
            "boss_diameter_mm": round(boss_radius * 2.0, 1),
            "distal_cup_wall_mm": round(wall_thickness_mm + 2.4, 2),
            "fillet_transition_enabled": True,
            "t_slot_ribs": 4,
        }
        if distal_boss_enabled
        else {"bolt_pattern": "Disabled / Positive Tooling Mold", "t_slot_ribs": 0}
    )

    return compiled, qa
