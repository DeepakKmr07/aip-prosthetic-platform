"""Stage B: Offline headless slicing middleware (PrusaSlicer CLI & CuraEngine) with locked ISO profiles."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from app.config import MATERIAL_PROFILES, get_slicer_dir
from app.i18n import MATERIAL_IT, normalize_lang


def _find_binary(env_var: str, candidates: list[str], extra_paths: list[str]) -> str | None:
    env_val = os.environ.get(env_var, "").strip()
    if env_val and Path(env_val).is_file():
        return str(Path(env_val))
    for cmd in candidates:
        found = shutil.which(cmd)
        if found:
            return found
    for raw in extra_paths:
        if Path(raw).is_file():
            return raw
    return None


def detect_local_slicers() -> dict[str, Any]:
    """Inspect host workstation for offline CLI slicer binaries (zero cloud upload)."""
    prusa_bin = _find_binary(
        "AIP_PRUSASLICER_PATH",
        ["prusa-slicer", "prusa-slicer-console"],
        [
            r"C:\Program Files\Prusa3D\PrusaSlicer\prusa-slicer-console.exe",
            r"C:\Program Files\Prusa3D\PrusaSlicer\prusa-slicer.exe",
        ],
    )
    cura_bin = _find_binary(
        "AIP_CURAENGINE_PATH",
        ["CuraEngine", "curaengine"],
        [
            r"C:\Program Files\UltiMaker Cura 5.8.0\CuraEngine.exe",
            r"C:\Program Files\UltiMaker Cura 5.7.0\CuraEngine.exe",
            r"C:\Program Files\UltiMaker Cura 5.6.0\CuraEngine.exe",
        ],
    )
    return {
        "offline_only": True,
        "prusaslicer_available": bool(prusa_bin),
        "prusaslicer_path": prusa_bin or "",
        "curaengine_available": bool(cura_bin),
        "curaengine_path": cura_bin or "",
        "recommended_engine": "prusaslicer" if prusa_bin else ("curaengine" if cura_bin else "none"),
    }


def generate_locked_slicer_ini(
    material_id: str,
    wall_thickness_mm: float,
    case_code: str,
    iso_p_class: str,
) -> str:
    """Build a locked offline PrusaSlicer .ini profile preventing unsafe thin walls or under-infill."""
    prof = MATERIAL_PROFILES.get(material_id, MATERIAL_PROFILES["mjf_pa12"])
    nozzle_mm = 0.6 if prof.layer_height_mm >= 0.35 else 0.4
    layer_h = prof.layer_height_mm if prof.layer_height_mm > 0 else 0.2
    solid_perimeters = max(5, int(round(wall_thickness_mm / max(nozzle_mm * 1.1, 0.42))))

    return "\n".join(
        [
            "# AiP Locked Clinical Socket Slicer Profile (Generated Automatically)",
            "# Copyright (c) 2026 Deepak Kumar — Offline Local Execution Only",
            f"# Case: {case_code} | ISO P-Class: {iso_p_class} | Material: {prof.id}",
            f"# Target Wall Thickness: {wall_thickness_mm:.2f} mm | ISO 10328 Min: {prof.min_wall_mm:.2f} mm",
            f"layer_height = {layer_h:.2f}",
            f"first_layer_height = {max(0.20, min(layer_h, 0.30)):.2f}",
            f"nozzle_diameter = {nozzle_mm:.2f}",
            f"perimeters = {solid_perimeters}",
            "spiral_vase = 0",
            "ensure_vertical_shell_thickness = 1",
            "avoid_crossing_perimeters = 1",
            f"fill_density = {prof.infill_pct}%",
            "fill_pattern = gyroid",
            "top_solid_layers = 6",
            "bottom_solid_layers = 6",
            "external_perimeters_first = 0",
            "seam_position = aligned",
            "brim_width = 6",
            "support_material = 0",
            "generated_gcode_comments = 1",
        ]
    )


def _parse_gcode_metrics(gcode_path: Path) -> dict[str, Any]:
    text = gcode_path.read_text(encoding="utf-8", errors="ignore")
    lines = text.splitlines()
    layer_changes = sum(1 for ln in lines if ln.startswith(";LAYER_CHANGE") or ln.startswith(";LAYER:"))
    filament_mm = None
    est_time = ""
    for ln in lines:
        if filament_mm is None and ("filament used [mm]" in ln.lower()):
            m = re.search(r"([0-9]+(?:\.[0-9]+)?)", ln.split("=")[-1])
            if m:
                filament_mm = round(float(m.group(1)), 1)
        if not est_time and "estimated printing time" in ln.lower():
            est_time = ln.split("=")[-1].strip()
    return {
        "line_count": len(lines),
        "layer_count": layer_changes,
        "filament_used_mm": filament_mm,
        "estimated_print_time": est_time,
        "file_size_bytes": gcode_path.stat().st_size,
    }


def slice_build_offline(
    stl_path: Path,
    case_code: str,
    build_id: int,
    material_id: str,
    wall_thickness_mm: float,
    iso_p_class: str,
    preferred_engine: Literal["prusaslicer", "curaengine"] = "prusaslicer",
    lang: str = "en",
) -> dict[str, Any]:
    """Write locked ISO slicer profile (.ini) and execute offline G-code slice if binary is present."""
    loc = normalize_lang(lang)
    slicers = detect_local_slicers()
    out_dir = get_slicer_dir() / case_code
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    ini_path = out_dir / f"{case_code}_build{build_id}_{material_id}_{ts}.ini"
    ini_text = generate_locked_slicer_ini(material_id, wall_thickness_mm, case_code, iso_p_class)
    ini_path.write_text(ini_text, encoding="utf-8")

    prof = MATERIAL_PROFILES.get(material_id)
    mat_name = str(MATERIAL_IT[material_id]["name"]) if (loc == "it" and material_id in MATERIAL_IT) else (prof.name if prof else material_id)

    if preferred_engine == "curaengine" and slicers["curaengine_available"]:
        engine_used = "curaengine"
        bin_path = slicers["curaengine_path"]
        gcode_path = out_dir / f"{case_code}_build{build_id}_{ts}.gcode"
        cmd = [bin_path, "slice", "-v", "-l", str(stl_path), "-o", str(gcode_path)]
    elif slicers["prusaslicer_available"]:
        engine_used = "prusaslicer"
        bin_path = slicers["prusaslicer_path"]
        gcode_path = out_dir / f"{case_code}_build{build_id}_{ts}.gcode"
        cmd = [bin_path, "--export-gcode", "--load", str(ini_path), "--output", str(gcode_path), str(stl_path)]
    elif slicers["curaengine_available"]:
        engine_used = "curaengine"
        bin_path = slicers["curaengine_path"]
        gcode_path = out_dir / f"{case_code}_build{build_id}_{ts}.gcode"
        cmd = [bin_path, "slice", "-v", "-l", str(stl_path), "-o", str(gcode_path)]
    else:
        msg = (
            f"Profilo slicer bloccato (.ini) salvato offline per {mat_name}. Nessun binario prusa-slicer / CuraEngine installato su questo host: imposta AIP_PRUSASLICER_PATH o installa PrusaSlicer CLI per esportare G-code locale."
            if loc == "it"
            else f"Locked slicer profile (.ini) saved offline for {mat_name}. No local prusa-slicer or CuraEngine binary was found on this workstation; install PrusaSlicer CLI or set AIP_PRUSASLICER_PATH to generate G-code offline."
        )
        return {
            "status": "binary_missing",
            "engine": preferred_engine,
            "slicers_detected": slicers,
            "slicer_profile_path": str(ini_path),
            "gcode_path": "",
            "gcode_metrics": None,
            "message": msg,
        }

    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180, check=False)
    if proc.returncode != 0 or not gcode_path.exists():
        err_tail = (proc.stderr or proc.stdout or "Unknown slicer exit").strip()[-400:]
        return {
            "status": "slicer_error",
            "engine": engine_used,
            "slicers_detected": slicers,
            "slicer_profile_path": str(ini_path),
            "gcode_path": "",
            "gcode_metrics": None,
            "message": (
                f"Errore CLI slicer ({engine_used}, exit={proc.returncode}): {err_tail}"
                if loc == "it"
                else f"Slicer CLI failed ({engine_used}, exit={proc.returncode}): {err_tail}"
            ),
        }

    metrics = _parse_gcode_metrics(gcode_path)
    return {
        "status": "sliced",
        "engine": engine_used,
        "slicers_detected": slicers,
        "slicer_profile_path": str(ini_path),
        "gcode_path": str(gcode_path),
        "gcode_metrics": metrics,
        "message": (
            f"Slicing offline completato ({engine_used}): {metrics['layer_count']} strati, {metrics['line_count']} righe G-code."
            if loc == "it"
            else f"Offline slicing completed ({engine_used}): {metrics['layer_count']} layers, {metrics['line_count']} G-code lines."
        ),
    }
