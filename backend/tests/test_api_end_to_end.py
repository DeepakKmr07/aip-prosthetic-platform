"""End-to-end FastAPI integration tests covering Layers 1 through 6 + Data/AI Lab."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.geometry.mesh_io import serialize_stl_binary
from app.geometry.sample_limbs import generate_sample_limb
from app.main import app


def test_full_six_layer_clinical_workflow():
    with TestClient(app) as client:
        # Health, open access mode, & specs
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/auth/status").json()["auth_required"] is False
        assert client.get("/api/cases").status_code == 200

        reg = client.post(
            "/api/auth/register",
            json={
                "full_name": "Dr. E2E Clinician",
                "email": "e2e-doctor@clinic.test",
                "signing_id": "MD-E2E-101",
                "role": "physician",
                "facility_name": "Bologna Lab",
                "password": "ClinicPassword#2026",
            },
        )
        assert reg.status_code == 201
        token = reg.json()["access_token"]
        client.headers.update({"Authorization": f"Bearer {token}"})

        specs = client.get("/api/meta/specs").json()
        assert specs["canonical_vertex_count"] == 3361

        # Seeded cases exist
        cases = client.get("/api/cases").json()
        assert len(cases) >= 2

        # Layer 1: Create new case & upload real binary STL scan
        create_resp = client.post(
            "/api/cases",
            json={
                "patient_ref": "TEST-PT-901",
                "amputation_level": "tt",
                "side": "L",
                "age": 48,
                "weight_kg": 84.0,
                "etiology": "trauma",
                "soft_tissue_profile": "moderate",
                "suspension_type": "suction",
            },
        )
        assert create_resp.status_code == 201
        case = create_resp.json()
        assert case["iso_p_class"] == "P5"
        cid = case["id"]

        raw_limb = generate_sample_limb("tt", "L", seed=99)
        stl_bytes = serialize_stl_binary(raw_limb)
        up_resp = client.post(
            f"/api/cases/{cid}/upload-scan",
            files={"file": ("patient_scan.stl", stl_bytes, "application/octet-stream")},
        )
        assert up_resp.status_code == 200
        assert up_resp.json()["is_watertight"] is True

        # Layer 2: Auto landmark & canonical registration
        lm_resp = client.post(f"/api/cases/{cid}/landmarks/auto")
        assert lm_resp.status_code == 200
        lm_data = lm_resp.json()
        assert lm_data["registration_metrics_json"]["canonical_vertex_count"] == 3361

        # Verify clinician landmarks
        save_lm = client.put(
            f"/api/cases/{cid}/landmarks",
            json={"landmarks": lm_data["landmarks_json"], "verified_by_clinician": True},
        )
        assert save_lm.status_code == 200
        assert save_lm.json()["verified_by_clinician"] is True

        # Layer 3: Generate synthetic pairs, train Tier 1 PCA+ADM, and run AI proposal
        syn = client.post("/api/datasets/generate-synthetic", json={"amputation_level": "tt", "count": 10, "seed": 55})
        assert syn.status_code == 200
        tr = client.post("/api/models/train", json={"amputation_level": "tt", "tier": "tier1_pca_adm", "n_components": 4})
        assert tr.status_code == 200
        assert tr.json()["pair_count"] == 10

        prop_resp = client.post(f"/api/cases/{cid}/ai-propose", json={"preferred_tier": "tier1_pca_adm"})
        assert prop_resp.status_code == 200
        rev = prop_resp.json()["revision"]
        assert rev["ai_tier_used"] == "tier1_pca_adm"

        # Layer 4: CAD studio zone edit + brush stroke + approve
        edited_zones = dict(rev["zone_params_json"])
        edited_zones["pt_bar_indent_mm"] = -5.5
        cad_resp = client.put(
            f"/api/cases/{cid}/revisions/current",
            json={
                "zone_params": edited_zones,
                "alignment_params": rev["alignment_params_json"],
                "trimline_params": rev["trimline_params_json"],
                "brush_strokes": [{"center": [35.0, 0.0, 120.0], "radius_mm": 20.0, "displacement_mm": -1.0, "mode": "sculpt"}],
                "approve": True,
                "approved_by": "Dr. Test CPO",
            },
        )
        assert cad_resp.status_code == 200
        assert cad_resp.json()["is_approved"] is True
        assert cad_resp.json()["delta_metrics_json"]["max_edit_delta_mm"] > 0.5

        # Heatmap JSON & trimline preview endpoints
        hm = client.get(f"/api/cases/{cid}/meshes/final_rp/json?heatmap_vs=canonical_up")
        assert hm.status_code == 200
        assert len(hm.json()["scalars_mm"]) == 3361
        assert len(client.get(f"/api/cases/{cid}/trimline-preview").json()["points"]) == 120

        # Layer 5: Guardrail block first, then valid compilation + downloads
        blocked = client.post(
            f"/api/cases/{cid}/cam/compile",
            json={"material_id": "mjf_pa12", "wall_thickness_mm": 4.0, "clinician_signoff": False},
        )
        assert blocked.status_code == 422

        compiled = client.post(
            f"/api/cases/{cid}/cam/compile",
            json={
                "material_id": "mjf_pa12",
                "wall_thickness_mm": 6.5,
                "distal_boss_enabled": True,
                "adjustable_panel_enabled": True,
                "panel_min_stop_mm": 1.0,
                "panel_max_stop_mm": 7.0,
                "clinician_signoff": True,
            },
        )
        assert compiled.status_code == 200
        bid = compiled.json()["id"]
        assert client.get(f"/api/cases/{cid}/cam/builds/{bid}/download/stl").status_code == 200
        assert client.get(f"/api/cases/{cid}/cam/builds/{bid}/download/threemf").status_code == 200
        annex = client.get(f"/api/cases/{cid}/cam/builds/{bid}/download/annex_xiii")
        assert annex.status_code == 200
        assert "Annex XIII" in annex.text

        # Layer 6: Follow-up visit with shrunk limb scan -> volume drift detection + promote to active learning
        shrunk_limb = generate_sample_limb("tt", "L", seed=99, circumference_scale=0.92)
        shrunk_stl = serialize_stl_binary(shrunk_limb)
        fu_resp = client.post(
            f"/api/cases/{cid}/followups",
            data={
                "socket_stage": "check_socket",
                "scs_score": "8.5",
                "peq_score": "81.0",
                "daily_wear_hours": "9.5",
                "steps_per_day": "4200",
                "symptoms_json": json.dumps(["pistoning_or_loose_fit"]),
                "notes": "Post-op edema reduction check",
            },
            files={"scan_file": ("followup.stl", shrunk_stl, "application/octet-stream")},
        )
        assert fu_resp.status_code == 200
        fu_data = fu_resp.json()
        assert fu_data["volume_drift_pct"] < -5.0
        assert fu_data["mdc_exceeded"] is True
        assert len(fu_data["troubleshooting_advice_json"]) >= 1

        promo = client.post(f"/api/cases/{cid}/promote-to-training?scs_score=8.9")
        assert promo.status_code == 200
        assert promo.json()["status"] == "promoted"

        # Seeded TF Right case (case_id=2): verify heatmap removes alignment tilt and compiles cleanly
        tf_hm = client.get("/api/cases/2/meshes/final_rp/json?heatmap_vs=canonical_up").json()
        assert len(tf_hm["scalars_mm"]) == 3361
        assert max(abs(x) for x in tf_hm["scalars_mm"]) < 15.0

        tf_compile = client.post(
            "/api/cases/2/cam/compile",
            json={"material_id": "mjf_pa12", "wall_thickness_mm": 6.5, "clinician_signoff": True},
        )
        assert tf_compile.status_code == 200
        assert tf_compile.json()["guardrail_passed"] is True

        # Italian (lang=it) clinical technicalities across specs, AI rationale, troubleshooting, guardrails, and Allegato XIII
        it_specs = client.get("/api/meta/specs?lang=it").json()
        assert it_specs["lang"] == "it"
        assert "Testa del Perone" in it_specs["landmarks"]["tt"]["Fibular Head"]["label"]
        assert "Barra Tendine Rotuleo" in it_specs["zones"]["tt"]["pt_bar_indent_mm"]["label"]
        assert "Nylon PA12" in it_specs["materials"]["mjf_pa12"]["name"]

        it_prop = client.post(
            "/api/cases/1/ai-propose",
            json={"preferred_tier": "tier0_rules", "lang": "it"},
        )
        assert it_prop.status_code == 200
        assert len(it_prop.json()["rationale"]) >= 1

        it_diag = client.post(
            "/api/troubleshoot",
            json={"amputation_level": "tf", "symptoms": ["distal_end_pain", "low_scarpa_pressure"], "lang": "it"},
        )
        assert it_diag.status_code == 200
        assert "NON Allungare" in it_diag.json()["advice"][0]["title"]

        it_eval = client.post(
            "/api/cases/2/cam/evaluate",
            json={"material_id": "mjf_pa12", "wall_thickness_mm": 4.0, "clinician_signoff": False, "lang": "it"},
        )
        assert it_eval.status_code == 200
        assert it_eval.json()["passed"] is False
        assert any("spessore parete" in msg.lower() for msg in it_eval.json()["issues"])

        it_compile = client.post(
            "/api/cases/2/cam/compile",
            json={"material_id": "mjf_pa12", "wall_thickness_mm": 6.5, "clinician_signoff": True, "lang": "it"},
        )
        assert it_compile.status_code == 200
        it_bid = it_compile.json()["id"]
        it_annex = client.get(f"/api/cases/2/cam/builds/{it_bid}/download/annex_xiii")
        assert it_annex.status_code == 200
        assert "Dichiarazione per Invaso Protesico Su Misura" in it_annex.text
        assert "Allegato XIII" in it_annex.text
