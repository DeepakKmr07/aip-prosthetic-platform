"""Tests for Layer 2 anatomical landmarking, R-to-L mirroring, and 3,361-vertex canonical registration."""

from __future__ import annotations

import numpy as np

from app.config import CANONICAL_VERTEX_COUNT
from app.geometry.landmarks import auto_estimate_landmarks, get_landmark_specs
from app.geometry.mesh_repair import inspect_mesh
from app.geometry.rectification import apply_rectification, compute_delta_metrics
from app.geometry.registration import register_to_canonical_grid
from app.geometry.sample_limbs import generate_sample_limb
from app.ml.rules_engine import propose_tier0_params


def test_canonical_registration_tt_and_tf_right_mirroring():
    for level, side in (("tt", "L"), ("tt", "R"), ("tf", "L"), ("tf", "R")):
        raw = generate_sample_limb(amputation_level=level, side=side, seed=33)
        # Rotate slightly in scanner space to verify alignment invariance
        raw.vertices = raw.vertices + np.array([15.0, -10.0, 25.0])

        lm = auto_estimate_landmarks(raw, amputation_level=level, side=side)
        expected_keys = set(get_landmark_specs(level).keys())
        assert expected_keys.issubset(lm.keys())

        canon_up, canon_lm, metrics = register_to_canonical_grid(
            raw, lm, amputation_level=level, side=side
        )
        assert len(canon_up.vertices) == CANONICAL_VERTEX_COUNT
        assert metrics["canonical_vertex_count"] == 3361
        assert metrics["mirrored_from_right"] is (side == "R")
        # Registration residual error should be tight (< 2.5 mm)
        assert metrics["p95_surface_error_mm"] < 2.5
        assert set(canon_lm.keys()) == expected_keys


def test_parametric_rectification_and_delta_metrics():
    raw = generate_sample_limb("tt", "L", seed=42)
    lm = auto_estimate_landmarks(raw, "tt", "L")
    canon_up, canon_lm, _ = register_to_canonical_grid(raw, lm, "tt", "L")

    proposal = propose_tier0_params({"amputation_level": "tt", "etiology": "trauma", "soft_tissue_profile": "moderate"})
    ai_mesh, ai_disp = apply_rectification(
        canon_up,
        amputation_level="tt",
        landmarks=canon_lm,
        zone_params=proposal["zone_params"],
        alignment_params=proposal["alignment_params"],
    )
    assert len(ai_mesh.vertices) == CANONICAL_VERTEX_COUNT
    assert np.min(ai_disp) < -2.0  # PT bar / ply compression present
    assert np.max(ai_disp) > 1.0   # Fibular/crest relief present

    edited_zones = dict(proposal["zone_params"])
    edited_zones["fibular_head_relief_mm"] += 2.0
    final_mesh, _ = apply_rectification(
        canon_up,
        amputation_level="tt",
        landmarks=canon_lm,
        zone_params=edited_zones,
        alignment_params=proposal["alignment_params"],
        brush_strokes=[{"center": [35.0, 0.0, 120.0], "radius_mm": 20.0, "displacement_mm": -1.5, "mode": "sculpt"}],
    )
    delta = compute_delta_metrics(ai_mesh, final_mesh, canon_up, "tt")
    assert delta["max_edit_delta_mm"] > 1.0
    assert delta["mean_edit_delta_mm"] > 0.01
    assert inspect_mesh(final_mesh)["non_manifold_edges"] == 0
