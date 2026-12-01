"""Stage C: Local workshop printer dispatch adapters & offline Central Fab MJF/SLS bundler."""

from __future__ import annotations

import ipaddress
import json
import os
import socket
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from app.config import MATERIAL_PROFILES, get_exports_dir
from app.i18n import MATERIAL_IT, normalize_lang


_CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")
_RFC1918_NETS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
)


def _is_cloud_runtime() -> bool:
    return bool(os.environ.get("RAILWAY_ENVIRONMENT") or os.environ.get("RAILWAY_PUBLIC_DOMAIN"))


def _is_allowed_workshop_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Permit only loopback or classic RFC 1918 workshop LAN IPs; block metadata/CGNAT/ULA."""
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped

    if (
        ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_unspecified
        or ip_obj.is_reserved
    ):
        return False

    if ip_obj.is_loopback:
        return True

    if isinstance(ip_obj, ipaddress.IPv4Address):
        if ip_obj in _CGNAT_NET:
            return False
        return any(ip_obj in net for net in _RFC1918_NETS)

    # IPv6 non-loopback (e.g., fd00::/8 Railway internal ULA) is blocked unless explicitly allowed
    return False


def _validate_local_printer_url(raw_url: str) -> str:
    """Enforce strict workshop-LAN/loopback dispatch and block cloud metadata / internal SSRF."""
    url = raw_url.strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Printer URL must include a valid http:// or https:// host on the workshop LAN.")
    if parsed.username or parsed.password:
        raise ValueError("Embedded credentials in printer URL are not permitted.")

    if _is_cloud_runtime() and os.environ.get("AIP_ENABLE_LAN_PRINTER_DISPATCH", "0") != "1":
        raise ValueError(
            "Direct LAN printer HTTP dispatch is disabled in cloud hosting mode to prevent SSRF; "
            "use Central Fab .ZIP / Bambu .gcode.3mf offline export or run AiP on your local workshop workstation."
        )

    if os.environ.get("AIP_ALLOW_REMOTE_PRINTER", "0") == "1":
        return url

    host = parsed.hostname.lower().strip("[]")
    if host in ("localhost", "127.0.0.1", "::1") or host.endswith(".local"):
        return url

    # Check IP literal first without DNS
    try:
        ip_lit = ipaddress.ip_address(host)
        if _is_allowed_workshop_ip(ip_lit):
            return url
        raise ValueError(
            f"Blocked non-workshop or reserved/metadata IP '{host}' (anti-SSRF protection)."
        )
    except ValueError as exc:
        if "Blocked non-workshop" in str(exc):
            raise

    # Resolve hostname and verify ALL returned A/AAAA addresses belong cleanly to workshop LAN
    try:
        infos = socket.getaddrinfo(host, None)
        resolved_ips = []
        for info in infos:
            addr = info[4][0].split("%")[0]
            resolved_ips.append(ipaddress.ip_address(addr))
        if resolved_ips and all(_is_allowed_workshop_ip(ip) for ip in resolved_ips):
            return url
    except OSError:
        pass

    raise ValueError(
        f"Refusing outbound dispatch to untrusted or unresolvable host '{host}'. "
        "Only local RFC 1918 LAN IPs or .local printers are allowed."
    )


def create_central_fab_bundle(
    case_dict: dict[str, Any],
    build_dict: dict[str, Any],
    shell_qa: dict[str, Any],
    trimline_params: dict[str, float],
    lang: str = "en",
) -> Path:
    """Create an offline Central Fab manufacturing ZIP (3MF, STL, trimlines, ISO 10993, Annex XIII)."""
    loc = normalize_lang(lang)
    case_code = case_dict["case_code"]
    out_dir = get_exports_dir() / case_code
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    zip_path = out_dir / f"{case_code}_CentralFab_MJF_Bundle_b{build_dict['id']}_{ts}.zip"

    mat_id = str(build_dict["material_id"])
    prof = MATERIAL_PROFILES.get(mat_id)
    if loc == "it" and mat_id in MATERIAL_IT:
        mat_name = str(MATERIAL_IT[mat_id]["name"])
        bio_note = str(MATERIAL_IT[mat_id]["biocompatibility_note"])
        steps = list(MATERIAL_IT[mat_id]["post_processing_steps"])
    else:
        mat_name = prof.name if prof else mat_id
        bio_note = prof.biocompatibility_note if prof else ""
        steps = list(prof.post_processing_steps) if prof else []

    manifest = {
        "copyright": "© 2026 Deepak Kumar",
        "bundle_type": "central_fab_mjf_sls_v1",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "case_code": case_code,
        "patient_ref": case_dict["patient_ref"],
        "iso_p_class": case_dict["iso_p_class"],
        "tecnico_ortopedico_id": case_dict["tecnico_ortopedico_id"],
        "material_id": mat_id,
        "material_name": mat_name,
        "wall_thickness_mm": build_dict["wall_thickness_mm"],
        "clinical_scope": prof.clinical_scope if prof else "definitive",
        "iso_10993_biocompatibility": bio_note,
        "mandatory_post_processing": steps,
        "hardware_interface": shell_qa.get("hardware_interface", {}),
        "trimline_params": trimline_params,
        "liner_scan_discipline": f"{case_dict['liner_type']} ({case_dict['liner_thickness_mm']} mm)",
    }

    checklist_lines = [
        "AiP — CENTRAL FABRICATION (HP MJF PA12 / EOS SLS PA11) & ISO 10993 CHECKLIST",
        "Copyright (c) 2026 Deepak Kumar",
        f"Case: {case_code} | Patient Ref: {case_dict['patient_ref']} | ISO Class: {case_dict['iso_p_class']}",
        f"Tecnico Ortopedico ID: {case_dict['tecnico_ortopedico_id']}",
        f"Material: {mat_name} | Wall: {build_dict['wall_thickness_mm']} mm",
        f"Hardware: {shell_qa.get('hardware_interface', {}).get('bolt_pattern', 'Standard Distal Boss')}",
        f"Biocompatibility: {bio_note}",
        "",
        "MANDATORY POST-PROCESSING BEFORE PATIENT FITTING:",
        *[f"  [ ] {idx + 1}. {step}" for idx, step in enumerate(steps)],
    ]

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("MANIFEST.json", json.dumps(manifest, indent=2))
        zf.writestr("ISO10993_POST_PROCESSING_CHECKLIST.txt", "\n".join(checklist_lines))
        for key in ("threemf_path", "stl_path", "annex_xiii_path", "dossier_json_path", "slicer_profile_path", "gcode_path"):
            val = build_dict.get(key)
            if val and Path(val).is_file():
                zf.write(val, arcname=Path(val).name)

    return zip_path


def package_bambu_gcode_3mf(
    threemf_path: Path,
    gcode_path: Path | None,
    out_path: Path,
    material_id: str,
) -> Path:
    """Wrap compiled 3MF + optional G-code cleanly into a .gcode.3mf container for Bambu LAN."""
    with zipfile.ZipFile(threemf_path, "r") as zin, zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            zout.writestr(item, zin.read(item.filename))
        if gcode_path and gcode_path.is_file():
            zout.write(gcode_path, arcname="Metadata/plate_1.gcode")
        zout.writestr(
            "Metadata/aip_bambu_note.json",
            json.dumps(
                {
                    "copyright": "© 2026 Deepak Kumar",
                    "material_id": material_id,
                    "protocol": "bambu_lan_ftps_990_mqtt_8883",
                    "has_plate_gcode": bool(gcode_path and gcode_path.is_file()),
                },
                indent=2,
            ),
        )
    return out_path


def dispatch_to_local_printer(
    protocol: str,
    build_dict: dict[str, Any],
    case_dict: dict[str, Any],
    shell_qa: dict[str, Any],
    trimline_params: dict[str, float],
    printer_url: str = "",
    api_key: str = "",
    device_serial: str = "",
    start_immediately: bool = False,
    lang: str = "en",
    http_client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Execute local printer dispatch (PrusaLink / Moonraker / OctoPrint / Bambu LAN / Central Fab)."""
    loc = normalize_lang(lang)
    case_code = case_dict["case_code"]
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    if protocol == "central_fab":
        zip_path = create_central_fab_bundle(case_dict, build_dict, shell_qa, trimline_params, lang=loc)
        return {
            "status": "bundled",
            "protocol": "central_fab",
            "artifact_path": str(zip_path),
            "artifact_download_type": "central_fab_zip",
            "started": False,
            "message": (
                f"Pacchetto completo Central Fab MJF/SLS esportato: {zip_path.name}"
                if loc == "it"
                else f"Complete Central Fab MJF/SLS bundle generated: {zip_path.name}"
            ),
        }

    stl_path = Path(build_dict.get("stl_path") or "")
    threemf_path = Path(build_dict.get("threemf_path") or "")
    gcode_raw = build_dict.get("gcode_path") or ""
    gcode_path = Path(gcode_raw) if gcode_raw and Path(gcode_raw).is_file() else None

    if protocol == "bambu_lan":
        if not threemf_path.is_file():
            raise ValueError("Compiled .3mf package missing for Bambu .gcode.3mf creation.")
        out_dir = get_exports_dir() / case_code
        out_dir.mkdir(parents=True, exist_ok=True)
        bambu_file = out_dir / f"{case_code}_build{build_dict['id']}_{ts}.gcode.3mf"
        package_bambu_gcode_3mf(threemf_path, gcode_path, bambu_file, build_dict["material_id"])
        clean_url = _validate_local_printer_url(printer_url) if printer_url.strip() else ""
        return {
            "status": "staged_bambu_3mf",
            "protocol": "bambu_lan",
            "artifact_path": str(bambu_file),
            "artifact_download_type": "bambu_3mf",
            "target_host": clean_url or device_serial or "LAN FTPS:990 + MQTT:8883",
            "started": False,
            "message": (
                f"Archivio .gcode.3mf pronto ({bambu_file.name}) per invio LAN Bambu via FTPS porta 990 + trigger MQTT 8883 (print.project_file)."
                if loc == "it"
                else f"Wrapped .gcode.3mf ready ({bambu_file.name}) for Bambu LAN FTPS port 990 + MQTT port 8883 (print.project_file)."
            ),
        }

    base_url = _validate_local_printer_url(printer_url)
    upload_path = gcode_path if gcode_path else (stl_path if stl_path.is_file() else threemf_path)
    if not upload_path.is_file():
        raise ValueError("No compiled geometry or G-code file available to upload.")
    if protocol in ("prusalink", "moonraker", "octoprint") and start_immediately and gcode_path is None:
        raise ValueError(
            "Slice G-code offline first (Stage B) before triggering start_immediately on FDM firmware."
            if loc == "en"
            else "Genera prima il G-code offline (Fase B) prima di avviare direttamente la stampa FDM."
        )

    payload_bytes = upload_path.read_bytes()
    client = http_client or httpx.Client(timeout=15.0, follow_redirects=False)
    close_after = http_client is None

    try:
        if protocol == "prusalink":
            headers = {"X-Api-Key": api_key} if api_key else {}
            info_res = client.get(f"{base_url}/api/v1/info", headers=headers)
            info_res.raise_for_status()
            put_headers = dict(headers)
            put_headers["Print-After-Upload"] = "?1" if start_immediately else "?0"
            put_res = client.put(
                f"{base_url}/api/v1/files/local/{upload_path.name}",
                headers=put_headers,
                content=payload_bytes,
            )
            put_res.raise_for_status()
            return {
                "status": "dispatched",
                "protocol": "prusalink",
                "target_host": base_url,
                "uploaded_filename": upload_path.name,
                "started": bool(start_immediately),
                "message": (
                    f"Inviato {upload_path.name} a PrusaLink ({base_url})."
                    if loc == "it"
                    else f"Dispatched {upload_path.name} to PrusaLink ({base_url})."
                ),
            }

        if protocol == "moonraker":
            info_res = client.get(f"{base_url}/printer/info")
            info_res.raise_for_status()
            up_res = client.post(
                f"{base_url}/server/files/upload",
                files={"file": (upload_path.name, payload_bytes, "application/octet-stream")},
                data={"print": "true" if start_immediately else "false"},
            )
            up_res.raise_for_status()
            return {
                "status": "dispatched",
                "protocol": "moonraker",
                "target_host": base_url,
                "uploaded_filename": upload_path.name,
                "started": bool(start_immediately),
                "message": (
                    f"Inviato {upload_path.name} a Klipper Moonraker ({base_url})."
                    if loc == "it"
                    else f"Dispatched {upload_path.name} to Klipper Moonraker ({base_url})."
                ),
            }

        if protocol == "octoprint":
            headers = {"X-Api-Key": api_key} if api_key else {}
            up_res = client.post(
                f"{base_url}/api/files/local",
                headers=headers,
                files={"file": (upload_path.name, payload_bytes, "application/octet-stream")},
                data={"select": "true", "print": "true" if start_immediately else "false"},
            )
            up_res.raise_for_status()
            return {
                "status": "dispatched",
                "protocol": "octoprint",
                "target_host": base_url,
                "uploaded_filename": upload_path.name,
                "started": bool(start_immediately),
                "message": (
                    f"Inviato {upload_path.name} a OctoPrint ({base_url})."
                    if loc == "it"
                    else f"Dispatched {upload_path.name} to OctoPrint ({base_url})."
                ),
            }
    finally:
        if close_after:
            client.close()

    raise ValueError(f"Unsupported dispatch protocol: {protocol}")
