"""Tests for Tier 0 propositional rules, synthetic UP/RP generator, Tier 1 PCA+ADM, and Tier 2 Bayesian SSM."""

from __future__ import annotations

from app.config import MANUAL_REPEATABILITY_95_MM
from app.geometry.mesh_io import load_mesh
from app.ml.rules_engine import diagnose_and_recommend
from app.ml.ssm_engine import predict_with_ssm, train_ssm_model
from app.ml.synthetic_data import generate_synthetic_up_rp_pairs


def test_propositional_troubleshooting_causal_rules():
    # Distal pain + low Scarpa pressure must NOT recommend lengthening; must recommend brim tightening
    advice_tf = diagnose_and_recommend("tf", ["distal_end_pain", "low_scarpa_pressure"])
    assert any(a["rule_id"] == "TF-CAUSAL-01" for a in advice_tf)
    assert advice_tf[0]["suggested_deltas"]["ischial_containment_mm"] < 0
    assert advice_tf[0]["suggested_deltas"]["scarpa_compression_mm"] < 0

    advice_tt = diagnose_and_recommend("tt", ["fibular_head_hotspot", "popliteal_pinch"])
    ids = {a["rule_id"] for a in advice_tt}
    assert "TT-RELIEF-01" in ids
    assert "TT-BRIM-04" in ids


def test_synthetic_pairs_and_tier1_tier2_ssm_training():
    pairs = generate_synthetic_up_rp_pairs(amputation_level="tt", count=15, seed=77)
    assert len(pairs) == 15

    # Tier 1: PCA + ADM on 15 pairs (single-clinic cold-start benchmark)
    res_t1 = train_ssm_model(pairs, amputation_level="tt", tier="tier1_pca_adm", n_components=4)
    assert res_t1["pair_count"] == 15
    assert res_t1["explained_variance_ratio"] > 0.70
    assert res_t1["cv_p95_mm"] <= MANUAL_REPEATABILITY_95_MM

    # Tier 2: Bayesian SSM on same pairs
    res_t2 = train_ssm_model(pairs, amputation_level="tt", tier="tier2_bayesian_ssm", n_components=4)
    assert res_t2["cv_p95_mm"] <= MANUAL_REPEATABILITY_95_MM

    sample_up = load_mesh(pairs[0]["up_mesh_path"])
    pred = predict_with_ssm(res_t2["artifact_path"], sample_up, pairs[0]["metadata"])
    assert "pt_bar_indent_mm" in pred["zone_params"]
    assert pred["uncertainty_rmse_mm"] >= 0.0
    assert len(pred["residual_disp_mm"]) == 3361
