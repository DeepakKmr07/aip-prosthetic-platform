"""Tests for security hardening (SEC-01..05), orientation confidence, Italian Annex XIII, and printer bridge."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.cam import slicer_service
from app.cam.printer_dispatch import dispatch_to_local_printer
from app.config import CORS_ALLOWED_ORIGINS, get_meshes_dir
from app.geometry.landmarks import assess_mesh_orientation_confidence
from app.geometry.mesh_io import load_mesh, serialize_stl_binary
from app.geometry.sample_limbs import generate_sample_limb
from app.main import app
from app.ml.ssm_engine import predict_with_ssm, train_ssm_model
from app.ml.synthetic_data import generate_synthetic_up_rp_pairs
from app.regulatory.annex_xiii import generate_annex_xiii_dossier


def test_pickle_free_ssm_serialization_and_rejection():
    pairs = generate_synthetic_up_rp_pairs(amputation_level="tt", count=14, seed=21)
    res = train_ssm_model(pairs, amputation_level="tt", tier="tier2_bayesian_ssm", n_components=4)
    art_path = Path(res["artifact_path"])
    assert art_path.suffix == ".npz"
    assert art_path.exists()
    assert art_path.with_suffix(".json").exists()
    assert not art_path.with_suffix(".pkl").exists()

    sample_up = load_mesh(pairs[0]["up_mesh_path"])
    pred = predict_with_ssm(art_path, sample_up, pairs[0]["metadata"])
    assert pred["tier"] == "tier2_bayesian_ssm"
    assert pred["uncertainty_rmse_mm"] >= 0.0

    with pytest.raises(ValueError, match="pickle-free"):
        predict_with_ssm(art_path.with_suffix(".pkl"), sample_up, pairs[0]["metadata"])


def _login_test_clinician(client: TestClient, suffix: str) -> dict[str, str]:
    resp = client.post(
        "/api/auth/register",
        json={
            "full_name": f"Dr. Security {suffix}",
            "signing_id": f"MD-SEC-{suffix}",
            "role": "physician",
            "password": "SecTestPassword#2026",
        },
    )
    if resp.status_code == 409:
        resp = client.post(
            "/api/auth/login",
            json={"identifier": f"MD-SEC-{suffix}", "password": "SecTestPassword#2026"},
        )
    assert resp.status_code in (200, 201)
    token = resp.json()["access_token"]
    client.headers.update({"Authorization": f"Bearer {token}"})
    return resp.json()["user"]


def test_cors_hardening_and_upload_bounds(monkeypatch: pytest.MonkeyPatch):
    assert "*" not in CORS_ALLOWED_ORIGINS
    assert "http://127.0.0.1:8000" in CORS_ALLOWED_ORIGINS

    # Simulate strict 1 KB upload bound for upload endpoint test
    monkeypatch.setattr("app.upload_guard.MAX_UPLOAD_BYTES", 1024)
    monkeypatch.setattr("app.routers.cases.read_upload_bounded.__defaults__", (1024, 1024), raising=False)

    with TestClient(app) as client:
        _login_test_clinician(client, "UPLOAD")
        # Allowed origin preflight succeeds; disallowed origin gets no Allow-Origin header
        ok_pre = client.options(
            "/api/cases",
            headers={"Origin": "http://127.0.0.1:8000", "Access-Control-Request-Method": "GET"},
        )
        assert ok_pre.headers.get("access-control-allow-origin") == "http://127.0.0.1:8000"

        bad_pre = client.options(
            "/api/cases",
            headers={"Origin": "https://untrusted.example.com", "Access-Control-Request-Method": "GET"},
        )
        assert bad_pre.headers.get("access-control-allow-origin") is None

        # Oversized binary STL triggers HTTP 413
        raw = generate_sample_limb("tt", "L", seed=12)
        stl_bytes = serialize_stl_binary(raw)
        assert len(stl_bytes) > 1024
        resp = client.post(
            "/api/cases/1/upload-scan",
            files={"file": ("oversized.stl", stl_bytes, "application/octet-stream")},
        )
        assert resp.status_code == 413


def test_gdpr_erasure_and_orphan_mesh_cleanup():
    with TestClient(app) as client:
        _login_test_clinician(client, "GDPR")
        created = client.post(
            "/api/cases",
            json={"patient_ref": "GDPR-DEL-01", "amputation_level": "tt", "side": "L"},
        ).json()
        cid = created["id"]
        ccode = created["case_code"]
        assert client.post(f"/api/cases/{cid}/generate-sample-scan", json={"seed": 7}).status_code == 200

        case_mesh_dir = get_meshes_dir() / ccode
        assert case_mesh_dir.exists() and any(case_mesh_dir.iterdir())

        # Create an orphan mesh file & stale .pkl in models; cleanup must scrub both without deleting active case/training files
        orphan_file = get_meshes_dir() / "stray_orphan.stl"
        orphan_file.write_text("solid orphan\nendsolid orphan\n", encoding="utf-8")
        cln = client.post("/api/cases/maintenance/cleanup-orphans")
        assert cln.status_code == 200
        assert cln.json()["orphan_files_removed"] >= 1
        assert not orphan_file.exists()
        assert case_mesh_dir.exists()

        # GDPR Art. 17 DELETE scrubs DB + all disk artifacts
        deleted = client.delete(f"/api/cases/{cid}")
        assert deleted.status_code == 200
        assert deleted.json()["case_code"] == ccode
        assert not case_mesh_dir.exists()
        assert client.get(f"/api/cases/{cid}").status_code == 404


def test_orientation_confidence_and_italian_annex_xiii_localization():
    raw = generate_sample_limb("tt", "L", seed=42)
    # Tilt limb 60 degrees away from world +Z so principal axis check flags ambiguous scanner orientation
    tilted = raw.copy()
    theta = np.radians(60.0)
    rot_y = np.array([[np.cos(theta), 0.0, np.sin(theta)], [0.0, 1.0, 0.0], [-np.sin(theta), 0.0, np.cos(theta)]])
    tilted.vertices = tilted.vertices @ rot_y.T
    orient = assess_mesh_orientation_confidence(tilted)
    assert orient["requires_anterior_check"] is True
    assert orient["confidence"] == "low"
    assert orient["warning_code"] == "tilted_scanner_axis"

    # Full Italian Annex XIII must contain zero leaked raw English tokens from case enums
    html_path, json_path = generate_annex_xiii_dossier(
        case_dict={
            "case_code": "AIP-IT-99",
            "patient_ref": "VEN-IT-99",
            "amputation_level": "tt",
            "side": "R",
            "weight_kg": 76.0,
            "activity_k_level": "K3",
            "iso_p_class": "P4",
            "liner_type": "Cuffia Silicone",
            "liner_thickness_mm": 3.0,
            "suspension_type": "suction",
            "etiology": "trauma",
            "soft_tissue_profile": "moderate",
            "prescribing_clinician": "Dr. M. Rossi",
            "tecnico_ortopedico_id": "TO-IT-99881",
        },
        revision_dict={
            "ai_tier_used": "tier0_rules",
            "model_version": "clinical-rules-v1",
            "revision_number": 1,
            "zone_params_json": {"pt_bar_indent_mm": -4.0},
            "alignment_params_json": {},
            "trimline_params_json": {},
            "delta_metrics_json": {"p95_edit_delta_mm": 1.1, "max_edit_delta_mm": 1.8},
        },
        cam_dict={
            "material_id": "mjf_pa12",
            "wall_thickness_mm": 6.5,
            "distal_boss_enabled": True,
            "adjustable_panel_enabled": False,
            "panel_min_stop_mm": 0.0,
            "panel_max_stop_mm": 8.0,
            "guardrail_passed": True,
        },
        landmark_metrics={"mean_surface_error_mm": 0.5, "p95_surface_error_mm": 1.1},
        shell_qa={"is_watertight": True, "volume_ml": 180.0, "face_count": 14000, "hardware_interface": {"bolt_pattern": "4x M6 36mm BCD", "distal_cup_wall_mm": 8.9}},
        lang="it",
    )
    html_text = html_path.read_text(encoding="utf-8")
    assert "Mean 0.5" not in html_text
    assert "tier0_rules" not in html_text
    assert "Media 0.5 mm" in html_text
    assert "Sottovuoto Passivo" in html_text
    assert "Traumatica" in html_text
    assert "10 anni" in html_text
    assert "ISO 10993" in html_text
    dossier = json.loads(json_path.read_text(encoding="utf-8"))
    assert dossier["manufacturer"]["ce_marking_exempt_custom_made"] is True


def test_cam_slicer_middleware_and_printer_dispatch_bridge(monkeypatch: pytest.MonkeyPatch):
    with TestClient(app) as client:
        _login_test_clinician(client, "CAM")
        compiled = client.post(
            "/api/cases/1/cam/compile",
            json={"material_id": "fdm_pla", "wall_thickness_mm": 7.5, "clinician_signoff": True},
        )
        assert compiled.status_code == 200
        bid = compiled.json()["id"]

        # Verify distal 4-hole pyramid hardware metadata in compiled shell QA
        detail = client.get("/api/cases/1").json()
        comp_mesh = [m for m in detail["meshes"] if m["role"] == "compiled_shell"][-1]
        hw = comp_mesh["qa_report_json"]["hardware_interface"]
        assert "4-hole M6 Pyramid Adapter" in hw["bolt_pattern"]
        assert hw["t_slot_ribs"] == 4

        # Slicing generates locked .ini even without host binary
        sl_res = client.post(f"/api/cases/1/cam/builds/{bid}/slice", json={"preferred_engine": "prusaslicer"})
        assert sl_res.status_code == 200
        assert sl_res.json()["status"] in ("binary_missing", "sliced")
        ini_dl = client.get(f"/api/cases/1/cam/builds/{bid}/download/slicer_ini")
        assert ini_dl.status_code == 200
        assert "fill_density = 40%" in ini_dl.text

        # Safety interlock blocks dispatch without all 3 confirmations
        blocked = client.post(
            f"/api/cases/1/cam/builds/{bid}/dispatch",
            json={
                "protocol": "central_fab",
                "confirmed_build_plate_clear": True,
                "confirmed_material_verified": False,
                "confirmed_post_processing": True,
            },
        )
        assert blocked.status_code == 422

        # Anti-SSRF blocks non-local remote printer URL
        ssrf = client.post(
            f"/api/cases/1/cam/builds/{bid}/dispatch",
            json={
                "protocol": "prusalink",
                "printer_url": "https://8.8.8.8",
                "confirmed_build_plate_clear": True,
                "confirmed_material_verified": True,
                "confirmed_post_processing": True,
            },
        )
        assert ssrf.status_code == 422

        # Central Fab offline ZIP bundle works end-to-end
        fab = client.post(
            f"/api/cases/1/cam/builds/{bid}/dispatch",
            json={
                "protocol": "central_fab",
                "confirmed_build_plate_clear": True,
                "confirmed_material_verified": True,
                "confirmed_post_processing": True,
            },
        )
        assert fab.status_code == 200
        zip_dl = client.get(f"/api/cases/1/cam/builds/{bid}/download/central_fab_zip")
        assert zip_dl.status_code == 200

        # Bambu LAN packages .gcode.3mf safely
        bambu = client.post(
            f"/api/cases/1/cam/builds/{bid}/dispatch",
            json={
                "protocol": "bambu_lan",
                "device_serial": "01P00A0001",
                "confirmed_build_plate_clear": True,
                "confirmed_material_verified": True,
                "confirmed_post_processing": True,
            },
        )
        assert bambu.status_code == 200
        assert bambu.json()["status"] == "staged_bambu_3mf"

    # Mocked PrusaLink & Moonraker local HTTP dispatch
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(f"{request.method} {request.url}")
        return httpx.Response(200, json={"ok": True})

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    stl_tmp = Path(compiled.json()["stl_path"])
    assert stl_tmp.exists()
    fake_build = {
        "id": bid,
        "material_id": "fdm_pla",
        "wall_thickness_mm": 7.5,
        "stl_path": str(stl_tmp),
        "threemf_path": compiled.json()["threemf_path"],
        "gcode_path": str(stl_tmp),  # reuse temp geometry as mock payload for G-code upload path check
    }
    pr = dispatch_to_local_printer(
        protocol="prusalink",
        build_dict=fake_build,
        case_dict={"case_code": "AIP-2026-001", "patient_ref": "VEN-PT-104", "iso_p_class": "P4", "tecnico_ortopedico_id": "TO-1", "liner_type": "Silicone", "liner_thickness_mm": 3.0},
        shell_qa={},
        trimline_params={},
        printer_url="http://192.168.1.50",
        api_key="test-key",
        start_immediately=True,
        http_client=mock_client,
    )
    assert pr["status"] == "dispatched"
    assert any("/api/v1/info" in u for u in seen_urls)
    assert any("/api/v1/files/local/" in u for u in seen_urls)

    # Also test mocked offline slicer subprocess invocation
    monkeypatch.setattr(
        slicer_service,
        "detect_local_slicers",
        lambda: {
            "offline_only": True,
            "prusaslicer_available": True,
            "prusaslicer_path": "prusa-slicer-mock",
            "curaengine_available": False,
            "curaengine_path": "",
            "recommended_engine": "prusaslicer",
        },
    )

    class _FakeProc:
        returncode = 0
        stdout = "ok"
        stderr = ""

    def fake_run(cmd, **_kwargs):
        out_idx = cmd.index("--output") + 1
        Path(cmd[out_idx]).write_text(";LAYER_CHANGE\nG1 X10 Y10\n; filament used [mm] = 1234.5\n", encoding="utf-8")
        return _FakeProc()

    monkeypatch.setattr(slicer_service.subprocess, "run", fake_run)
    sl_mocked = slicer_service.slice_build_offline(
        stl_path=stl_tmp,
        case_code="AIP-2026-001",
        build_id=bid,
        material_id="fdm_pla",
        wall_thickness_mm=7.5,
        iso_p_class="P4",
    )
    assert sl_mocked["status"] == "sliced"
    assert sl_mocked["gcode_metrics"]["layer_count"] == 1
    assert sl_mocked["gcode_metrics"]["filament_used_mm"] == 1234.5


def test_optional_basic_auth_guard_for_public_hosting(monkeypatch: pytest.MonkeyPatch):
    import base64

    monkeypatch.setenv("AIP_REQUIRE_AUTH", "true")
    monkeypatch.setenv("AIP_BASIC_AUTH_USER", "clinician")
    monkeypatch.setenv("AIP_BASIC_AUTH_PASSWORD", "P@ss:word#1")

    with TestClient(app) as client:
        # Healthcheck stays public
        assert client.get("/api/health").status_code == 200
        # Cross-origin unauthenticated API request returns 401 WITH CORS + security headers
        unauth = client.get(
            "/api/cases",
            headers={"Origin": "https://aip-studio.deepakofficial0796.workers.dev"},
        )
        assert unauth.status_code == 401
        assert unauth.headers.get("access-control-allow-origin") == "https://aip-studio.deepakofficial0796.workers.dev"
        assert unauth.headers.get("x-content-type-options") == "nosniff"
        # Wrong password stays rejected
        bad_token = base64.b64encode(b"clinician:wrong").decode("ascii")
        assert client.get("/api/cases", headers={"Authorization": f"Basic {bad_token}"}).status_code == 401
        # Valid credentials (with @ and : characters) succeed
        token = base64.b64encode(b"clinician:P@ss:word#1").decode("ascii")
        ok = client.get(
            "/api/cases",
            headers={
                "Authorization": f"Basic {token}",
                "Origin": "https://aip-studio.deepakofficial0796.workers.dev",
            },
        )
        assert ok.status_code == 200
        assert ok.headers.get("access-control-allow-origin") == "https://aip-studio.deepakofficial0796.workers.dev"


def test_adversarial_ssrf_parser_bombs_path_containment_and_headers(monkeypatch: pytest.MonkeyPatch):
    import struct
    from fastapi import HTTPException
    from app.cam.printer_dispatch import _validate_local_printer_url
    from app.geometry.mesh_io import parse_obj_text, parse_ply_bytes, parse_stl_bytes
    from app.services import assert_path_within_data_dir

    # 1. Anti-SSRF blocks metadata IP, CGNAT, ULA, IPv4-mapped IPv6, embedded creds, and cloud mode LAN HTTP
    for bad_url in (
        "http://169.254.169.254/latest/meta-data/",
        "http://100.64.0.1/",
        "http://[fd12:130f:bc60::1]:8080/",
        "http://[::ffff:169.254.169.254]/",
        "http://admin:pass@192.168.1.50/",
    ):
        with pytest.raises(ValueError):
            _validate_local_printer_url(bad_url)

    assert _validate_local_printer_url("http://192.168.1.50") == "http://192.168.1.50"

    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "aip-studio-production.up.railway.app")
    with pytest.raises(ValueError, match="disabled in cloud hosting mode"):
        _validate_local_printer_url("http://192.168.1.50")
    monkeypatch.delenv("RAILWAY_PUBLIC_DOMAIN", raising=False)

    # 2. Pre-allocation parser bombs, NaN/Inf, and out-of-range face indices are rejected
    forged_ply = b"ply\nformat ascii 1.0\nelement vertex 999999999\nelement face 10\nend_header\n"
    with pytest.raises(ValueError, match="exceed safe limits"):
        parse_ply_bytes(forged_ply)

    truncated_forged_stl = b"\x00" * 80 + struct.pack("<I", 999999) + b"\x00" * 100
    with pytest.raises(ValueError, match="Unable to parse STL"):
        parse_stl_bytes(truncated_forged_stl)

    oversized_stl = b"\x00" * 80 + struct.pack("<I", 500001) + b"\x00" * (500001 * 50)
    with pytest.raises(ValueError, match="exceeds safe limit"):
        parse_stl_bytes(oversized_stl)

    nan_obj = "v 0 0 0\nv nan 1 0\nv 0 1 0\nv 0 0 1\nf 1 2 3\nf 1 2 4\nf 1 3 4\nf 2 3 4\n"
    with pytest.raises(ValueError, match="non-finite"):
        parse_obj_text(nan_obj)

    oob_obj = "v 0 0 0\nv 1 0 0\nv 0 1 0\nv 0 0 1\nf 1 2 99\nf 1 2 4\nf 1 3 4\nf 2 3 4\n"
    with pytest.raises(ValueError, match="out-of-range"):
        parse_obj_text(oob_obj)

    # 3. Path containment blocks directory escape
    with pytest.raises(HTTPException) as exc_info:
        assert_path_within_data_dir(Path(__file__).resolve())
    assert exc_info.value.status_code == 403

    # 4. Security headers enforced across HTTP responses
    with TestClient(app) as client:
        r = client.get("/api/health")
        assert r.status_code == 200
        assert r.headers.get("x-content-type-options") == "nosniff"
        assert r.headers.get("x-frame-options") == "DENY"
        assert r.headers.get("referrer-policy") == "no-referrer"


def test_clinician_account_registration_email_and_doctor_id_flow(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AIP_REQUIRE_AUTH", "true")
    with TestClient(app) as client:
        # 1. All clinical & dev endpoints fail closed unauthenticated
        for protected in ("/api/cases", "/api/datasets/summary", "/api/cam/slicers"):
            assert client.get(protected).status_code == 401

        # 2. Cannot register without either email or signing_id
        missing_id = client.post(
            "/api/auth/register",
            json={"full_name": "No Identifier", "password": "ValidPassword123!"},
        )
        assert missing_id.status_code == 422

        # 3. Register with Email ID only -> access protected case creation -> logout revokes session
        reg_email = client.post(
            "/api/auth/register",
            json={
                "full_name": "Dr. Elena Conti",
                "email": "Elena.Conti@OrthoLab.it",
                "role": "physician",
                "facility_name": "Milano Ortho",
                "password": "ClinicPassword!99",
            },
        )
        assert reg_email.status_code == 201
        tok1 = reg_email.json()["access_token"]
        assert reg_email.json()["user"]["email"] == "elena.conti@ortholab.it"
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok1}"}).status_code == 200
        assert client.post("/api/auth/logout", headers={"Authorization": f"Bearer {tok1}"}).status_code == 200
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok1}"}).status_code == 401

        # 4. Register with Doctor / Signing ID only -> login case-insensitively with Signing ID -> auto-attributes case
        reg_doc = client.post(
            "/api/auth/register",
            json={
                "full_name": "Dr. Marco Ferri",
                "signing_id": "MD-IT-7781",
                "role": "tecnico_ortopedico",
                "facility_name": "Roma Prosthetics",
                "password": "DoctorPassword!88",
            },
        )
        assert reg_doc.status_code == 201
        dup = client.post(
            "/api/auth/register",
            json={"full_name": "Dup", "signing_id": "md-it-7781", "password": "DoctorPassword!88"},
        )
        assert dup.status_code == 409

        login_doc = client.post(
            "/api/auth/login",
            json={"identifier": "md-it-7781", "password": "DoctorPassword!88"},
        )
        assert login_doc.status_code == 200
        tok2 = login_doc.json()["access_token"]
        created = client.post(
            "/api/cases",
            headers={"Authorization": f"Bearer {tok2}"},
            json={"patient_ref": "AUTH-PT-01", "amputation_level": "tt", "side": "L"},
        )
        assert created.status_code == 201
        assert created.json()["prescribing_clinician"] == "Dr. Marco Ferri"
        assert created.json()["tecnico_ortopedico_id"] == "MD-IT-7781"

        # 5. Wrong password rejected cleanly
        bad_login = client.post(
            "/api/auth/login",
            json={"identifier": "elena.conti@ortholab.it", "password": "WrongPassword!"},
        )
        assert bad_login.status_code == 401
