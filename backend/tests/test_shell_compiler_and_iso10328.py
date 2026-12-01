"""Tests for Layer 5 ISO 10328 guardrails and watertight 3D socket shell compilation."""

from __future__ import annotations

from app.geometry.landmarks import auto_estimate_landmarks
from app.geometry.mesh_repair import inspect_mesh
from app.geometry.rectification import apply_rectification, get_default_trimline
from app.geometry.registration import register_to_canonical_grid
from app.geometry.sample_limbs import generate_sample_limb
from app.geometry.shell_compiler import compile_socket_shell, evaluate_iso10328_guardrails
from app.ml.rules_engine import propose_tier0_params


def test_iso10328_guardrails_block_unsafe_configs():
    # Thin PA12 wall (< 6.0 mm) + missing signoff should fail
    res = evaluate_iso10328_guardrails(
        material_id="mjf_pa12",
        wall_thickness_mm=4.5,
        distal_boss_enabled=False,
        adjustable_panel_enabled=True,
        panel_min_stop_mm=0.0,
        panel_max_stop_mm=18.0,
        clinician_signoff=False,
        landmarks_verified=False,
        weight_kg=95.0,
        iso_p_class="P4",
    )
    assert res["passed"] is False
    assert len(res["issues"]) >= 5


def test_compiled_socket_shell_is_watertight_across_materials_and_sides():
    for level, side, mat, wall in (
        ("tt", "L", "mjf_pa12", 6.5),
        ("tt", "R", "fdm_pla", 7.0),
        ("tf", "L", "cf_reinforced", 5.5),
        ("tf", "R", "cnc_carve", 4.0),
    ):
        raw = generate_sample_limb(amputation_level=level, side=side, seed=19)
        lm = auto_estimate_landmarks(raw, level, side)
        canon_up, canon_lm, _ = register_to_canonical_grid(raw, lm, level, side)
        t0 = propose_tier0_params({"amputation_level": level})
        final_rp, _ = apply_rectification(
            canon_up,
            amputation_level=level,
            landmarks=canon_lm,
            zone_params=t0["zone_params"],
            alignment_params=t0["alignment_params"],
        )

        shell, qa = compile_socket_shell(
            final_rp=final_rp,
            trimline_params=get_default_trimline(level),
            material_id=mat,
            wall_thickness_mm=wall,
            distal_boss_enabled=(mat != "cnc_carve"),
            adjustable_panel_enabled=(mat == "mjf_pa12"),
            iso_p_class="P4",
            side=side,
        )
        assert qa["is_watertight"] is True, f"Failed watertightness for {level}/{side}/{mat}: {qa}"
        assert qa["boundary_edges"] == 0
        assert qa["non_manifold_edges"] == 0
        assert qa["signed_volume_ml"] > 50.0
        assert len(shell.vertices) > 3000
