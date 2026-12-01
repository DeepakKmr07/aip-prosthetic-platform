"""EU MDR Article 2(3) & Annex XIII Custom-Made Device Statement + ISO 10328 / 10993 Dossier."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from typing import Any

from app.config import MATERIAL_PROFILES, get_exports_dir
from app.i18n import (
    AI_TIER_LABELS,
    CLINICAL_SCOPE_LABELS,
    ETIOLOGY_LABELS,
    MATERIAL_IT,
    SIDE_LABELS,
    SUSPENSION_LABELS,
    TISSUE_LABELS,
    ZONE_LABELS_IT,
    normalize_lang,
)


def generate_annex_xiii_dossier(
    case_dict: dict[str, Any],
    revision_dict: dict[str, Any],
    cam_dict: dict[str, Any],
    landmark_metrics: dict[str, Any],
    shell_qa: dict[str, Any],
    lang: str = "en",
) -> tuple[Path, Path]:
    """Write EU MDR Annex XIII statement (printable HTML) and IEC 62304 audit JSON in EN or IT."""
    loc = normalize_lang(lang)
    exports_dir = get_exports_dir() / case_dict["case_code"]
    exports_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    html_path = exports_dir / f"{case_dict['case_code']}_Annex_XIII_{loc}_{ts}.html"
    json_path = exports_dir / f"{case_dict['case_code']}_Dossier_{loc}_{ts}.json"

    mat_id = str(cam_dict["material_id"])
    mat = MATERIAL_PROFILES.get(mat_id)
    if loc == "it" and mat_id in MATERIAL_IT:
        mat_name = str(MATERIAL_IT[mat_id]["name"])
        bio_note = str(MATERIAL_IT[mat_id]["biocompatibility_note"])
        post_steps = list(MATERIAL_IT[mat_id]["post_processing_steps"])
    else:
        mat_name = mat.name if mat else mat_id
        bio_note = mat.biocompatibility_note if mat else ""
        post_steps = list(mat.post_processing_steps) if mat else []

    scope_key = mat.clinical_scope if mat else "definitive"
    scope_label = CLINICAL_SCOPE_LABELS[loc].get(scope_key, scope_key)

    susp_key = str(case_dict.get("suspension_type", ""))
    susp_label = SUSPENSION_LABELS[loc].get(susp_key, susp_key)

    et_key = str(case_dict.get("etiology", ""))
    et_label = ETIOLOGY_LABELS[loc].get(et_key, et_key)

    tis_key = str(case_dict.get("soft_tissue_profile", ""))
    tis_label = TISSUE_LABELS[loc].get(tis_key, tis_key)

    side_key = str(case_dict.get("side", "L"))
    side_label = SIDE_LABELS[loc].get(side_key, side_key)

    tier_raw = str(revision_dict.get("ai_tier_used") or "tier0_rules")
    tier_label = AI_TIER_LABELS[loc].get(tier_raw, tier_raw)

    if loc == "it":
        level_label = "Transtibiale (Sotto-ginocchio)" if case_dict["amputation_level"] == "tt" else "Transfemorale (Sopra-ginocchio)"
    else:
        level_label = "Transtibial (Below-Knee)" if case_dict["amputation_level"] == "tt" else "Transfemoral (Above-Knee)"

    liner_scanned_note = (
        f"Scansione acquisita sopra cuffia protesica prevista da {case_dict['liner_thickness_mm']} mm ({case_dict['liner_type']})."
        if loc == "it"
        else f"Residual limb scanned over intended {case_dict['liner_thickness_mm']} mm prosthetic liner ({case_dict['liner_type']})."
    )

    dossier = {
        "language": loc,
        "copyright": "© 2026 Deepak Kumar",
        "regulatory_pathway": (
            "Regolamento (UE) 2017/745 (MDR) Art. 2(3) e Allegato XIII — Dispositivo Medico Su Misura (Ministero della Salute)"
            if loc == "it"
            else "EU MDR 2017/745 Article 2(3) & Annex XIII — Custom-Made Medical Device"
        ),
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "manufacturer": {
            "tecnico_ortopedico_id": case_dict["tecnico_ortopedico_id"],
            "prescribing_clinician": case_dict["prescribing_clinician"],
            "ce_marking_exempt_custom_made": True,
            "retention_policy": (
                "Conservazione minima 10 anni ai sensi dell'Allegato XIII Sez. 4 MDR (UE) 2017/745"
                if loc == "it"
                else "10 years minimum per EU MDR Annex XIII Sec. 4"
            ),
        },
        "patient_pseudonymized": {
            "case_code": case_dict["case_code"],
            "patient_ref": case_dict["patient_ref"],
            "amputation_level": level_label,
            "side": side_label,
            "weight_kg": case_dict["weight_kg"],
            "activity_k_level": case_dict["activity_k_level"],
            "iso_p_class": case_dict["iso_p_class"],
            "liner": f"{case_dict['liner_type']} ({case_dict['liner_thickness_mm']} mm)",
            "liner_scan_discipline": liner_scanned_note,
            "suspension_type": susp_label,
            "etiology": et_label,
            "soft_tissue_profile": tis_label,
        },
        "traceability": {
            "ai_tier_used": tier_label,
            "ai_tier_code": tier_raw,
            "model_version": revision_dict.get("model_version"),
            "revision_number": revision_dict.get("revision_number"),
            "approved_by": revision_dict.get("approved_by") or case_dict["prescribing_clinician"],
            "registration_metrics": landmark_metrics,
            "zone_params": revision_dict.get("zone_params_json", {}),
            "alignment_params": revision_dict.get("alignment_params_json", {}),
            "trimline_params": revision_dict.get("trimline_params_json", {}),
            "clinician_delta_metrics": revision_dict.get("delta_metrics_json", {}),
        },
        "structural_cam": {
            "material": mat_name,
            "clinical_scope": scope_label,
            "wall_thickness_mm": cam_dict["wall_thickness_mm"],
            "distal_boss_enabled": cam_dict["distal_boss_enabled"],
            "distal_hardware_interface": shell_qa.get("hardware_interface", {}),
            "adjustable_panel_enabled": cam_dict["adjustable_panel_enabled"],
            "panel_stops_mm": [cam_dict["panel_min_stop_mm"], cam_dict["panel_max_stop_mm"]],
            "iso_10328_guardrail_passed": cam_dict["guardrail_passed"],
            "iso_10993_biocompatibility": bio_note,
            "mandatory_post_processing": post_steps,
            "compiled_shell_qa": shell_qa,
        },
    }
    json_path.write_text(json.dumps(dossier, indent=2), encoding="utf-8")

    delta = revision_dict.get("delta_metrics_json", {})
    zone_rows = "".join(
        f"<tr><td>{escape(ZONE_LABELS_IT.get(str(k), str(k)) if loc == 'it' else str(k))}</td><td><strong>{escape(str(v))}</strong></td></tr>"
        for k, v in revision_dict.get("zone_params_json", {}).items()
    )
    post_li = "".join(f"<li>{escape(step)}</li>" for step in post_steps)

    mean_err = landmark_metrics.get("mean_surface_error_mm", "N/A")
    p95_err = landmark_metrics.get("p95_surface_error_mm", "N/A")
    delta_p95 = delta.get("p95_edit_delta_mm", 0.0)
    delta_max = delta.get("max_edit_delta_mm", 0.0)
    hw_info = shell_qa.get("hardware_interface") or {}

    if loc == "it":
        title_txt = f"Dichiarazione Allegato XIII MDR — {escape(case_dict['case_code'])}"
        badge_txt = "REGOLAMENTO (UE) 2017/745 ART. 2(3) &amp; ALLEGATO XIII &bull; DISPOSITIVO SU MISURA"
        h1_txt = "Dichiarazione per Invaso Protesico Su Misura"
        meta_line = (
            f"<strong>Codice Caso:</strong> {escape(case_dict['case_code'])} &nbsp;|&nbsp; "
            f"<strong>ID Paziente Pseudonimizzato:</strong> {escape(case_dict['patient_ref'])} &nbsp;|&nbsp; "
            f"<strong>Generato:</strong> {escape(dossier['generated_utc'])}"
        )
        sec1 = "1. Prescrizione e Specifiche Cliniche"
        l_clin, l_to = "Medico Prescrittore", "Tecnico Ortopedico / Iscrizione Ministero Salute"
        l_lvl, l_iso = "Livello Anatomico e Lato", "Classe di Carico ISO 10328"
        l_lin, l_et = "Cuffia (Liner) e Sospensione", "Eziologia / Tessuti Molli"
        sec2 = "2. Tracciabilità IA Human-in-the-Loop &amp; CAD"
        l_ai, l_app = "Livello IA e Versione Modello", "Revisione Approvata Da"
        l_reg, l_del = "Errore Registrazione Canonica", "Delta Modifica Clinica (95%)"
        reg_val = f"Media {mean_err} mm / 95% {p95_err} mm"
        del_val = f"{delta_p95} mm (Massimo {delta_max} mm)"
        l_zone_h, l_val_h = "Zona di Rettifica Parametrica", "Valore Clinico Approvato"
        sec3 = "3. Verifica Strutturale ISO 10328, Biocompatibilità ISO 10993 e Post-Lavorazione"
        l_mat, l_wall = "Materiale e Destinazione d'Uso", "Spessore Parete"
        l_boss, l_wt = "Interfaccia Distale Piramidale 4 Fori", "Verifica Guscio a Tenuta Stagna"
        l_bio, l_post = "Biocompatibilità Cutanea (ISO 10993)", "Protocollo Post-Stampa Obbligatorio"
        boss_val = (
            f"Abilitata ({escape(str(hw_info.get('bolt_pattern', '4x M6 36mm BCD')))} | {hw_info.get('distal_cup_wall_mm', cam_dict['wall_thickness_mm'])} mm)"
            if cam_dict["distal_boss_enabled"]
            else "N/D (Modello Positivo)"
        )
        wt_val = f"Tenuta stagna: {'Sì' if shell_qa.get('is_watertight') else 'No'} | Volume: {shell_qa.get('volume_ml')} mL | Facce: {shell_qa.get('face_count')}"
        decl = (
            "<strong>Dichiarazione di Conformità Allegato XIII (Fabbricante Su Misura / Tecnico Ortopedico):</strong> "
            "Il presente invaso protesico su misura è fabbricato esclusivamente per il paziente sopra identificato sulla base di prescrizione medica scritta. "
            "In quanto dispositivo su misura ai sensi dell'Art. 2(3) del Regolamento (UE) 2017/745 (MDR), è esente da marcatura CE ma è pienamente conforme ai Requisiti Generali di Sicurezza e Prestazione (Allegato I). "
            "Il fascicolo tecnico, la scansione iniziale, la proposta IA, il log dei delta clinici e le verifiche ISO 10328 / 10993 sono conservati per almeno <strong>10 anni</strong>."
        )
    else:
        title_txt = f"EU MDR Annex XIII Statement — {escape(case_dict['case_code'])}"
        badge_txt = "EU MDR 2017/745 ARTICLE 2(3) &amp; ANNEX XIII &bull; CUSTOM-MADE MEDICAL DEVICE"
        h1_txt = "Statement for Custom-Made Prosthetic Socket"
        meta_line = (
            f"<strong>Case Code:</strong> {escape(case_dict['case_code'])} &nbsp;|&nbsp; "
            f"<strong>Pseudonymized Patient ID:</strong> {escape(case_dict['patient_ref'])} &nbsp;|&nbsp; "
            f"<strong>Generated:</strong> {escape(dossier['generated_utc'])}"
        )
        sec1 = "1. Prescription &amp; Clinical Specifications"
        l_clin, l_to = "Prescribing Clinician", "Tecnico Ortopedico / Manufacturer ID"
        l_lvl, l_iso = "Anatomical Level &amp; Side", "ISO 10328 Load Class"
        l_lin, l_et = "Liner &amp; Suspension", "Etiology / Tissue"
        sec2 = "2. Human-in-the-Loop AI &amp; CAD Audit Trail"
        l_ai, l_app = "AI Co-Pilot Tier &amp; Version", "Revision Approved By"
        l_reg, l_del = "Canonical Registration Error", "Clinician Edit Delta (95%)"
        reg_val = f"Mean {mean_err} mm / 95% {p95_err} mm"
        del_val = f"{delta_p95} mm (Max {delta_max} mm)"
        l_zone_h, l_val_h = "Parametric Rectification Zone", "Approved Clinical Value"
        sec3 = "3. ISO 10328 Structural, ISO 10993 Biocompatibility &amp; Post-Processing"
        l_mat, l_wall = "Material &amp; Clinical Scope", "Wall Thickness"
        l_boss, l_wt = "Distal 4-Hole Pyramid Interface", "Watertight Shell Verification"
        l_bio, l_post = "Skin-Contact Biocompatibility (ISO 10993)", "Mandatory Post-Processing Protocol"
        boss_val = (
            f"Enabled ({escape(str(hw_info.get('bolt_pattern', '4x M6 36mm BCD')))} | {hw_info.get('distal_cup_wall_mm', cam_dict['wall_thickness_mm'])} mm)"
            if cam_dict["distal_boss_enabled"]
            else "N/A (Positive Mold)"
        )
        wt_val = f"Watertight: {shell_qa.get('is_watertight')} | Volume: {shell_qa.get('volume_ml')} mL | Faces: {shell_qa.get('face_count')}"
        decl = (
            "<strong>Annex XIII Conformity Declaration:</strong> This custom-made prosthetic socket is manufactured exclusively for the above-identified patient under a written prescription. "
            "Pursuant to EU MDR 2017/745 Article 2(3), custom-made devices are exempt from CE marking while conforming fully to Annex I General Safety and Performance Requirements. "
            "Technical documentation, baseline scan, AI proposal, clinician edit delta logs, and ISO 10328 / 10993 records are retained for at least <strong>10 years</strong>."
        )

    html = f"""<!DOCTYPE html>
<html lang="{loc}">
<head>
<meta charset="UTF-8">
<title>{title_txt}</title>
<style>
  body {{ font-family: 'Segoe UI', Arial, sans-serif; color: #1e293b; max-width: 860px; margin: 32px auto; padding: 0 20px; line-height: 1.5; }}
  h1, h2 {{ color: #0f766e; }}
  .badge {{ display: inline-block; padding: 4px 10px; border-radius: 999px; background: #f0fdfa; border: 1px solid #99f6e4; color: #115e59; font-size: 12px; font-weight: 600; }}
  table {{ width: 100%; border-collapse: collapse; margin: 14px 0 24px; font-size: 13px; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 8px 10px; text-align: left; vertical-align: top; }}
  th {{ background: #f8fafc; }}
  .sig {{ margin-top: 28px; padding: 16px; border: 1px solid #cbd5e1; border-radius: 8px; background: #faf8f5; font-size: 13px; }}
  ul {{ margin: 4px 0 4px 18px; padding: 0; }}
</style>
</head>
<body>
  <div class="badge">{badge_txt}</div>
  <h1>{h1_txt}</h1>
  <p>{meta_line}</p>

  <h2>{sec1}</h2>
  <table>
    <tr><th>{l_clin}</th><td>{escape(case_dict['prescribing_clinician'])}</td><th>{l_to}</th><td>{escape(case_dict['tecnico_ortopedico_id'])}</td></tr>
    <tr><th>{l_lvl}</th><td>{escape(level_label)} ({escape(side_label)})</td><th>{l_iso}</th><td>{escape(case_dict['iso_p_class'])} ({case_dict['weight_kg']} kg, {escape(case_dict['activity_k_level'])})</td></tr>
    <tr><th>{l_lin}</th><td>{escape(case_dict['liner_type'])} ({case_dict['liner_thickness_mm']} mm) / {escape(susp_label)}</td><th>{l_et}</th><td>{escape(et_label)} / {escape(tis_label)}</td></tr>
  </table>
  <p style="font-size:12px; color:#475569; margin-top:-10px;">{escape(liner_scanned_note)}</p>

  <h2>{sec2}</h2>
  <table>
    <tr><th>{l_ai}</th><td>{escape(tier_label)} ({escape(str(revision_dict.get('model_version')))})</td><th>{l_app}</th><td>{escape(str(revision_dict.get('approved_by') or case_dict['prescribing_clinician']))}</td></tr>
    <tr><th>{l_reg}</th><td>{escape(reg_val)}</td><th>{l_del}</th><td>{escape(del_val)}</td></tr>
  </table>

  <table>
    <thead><tr><th>{l_zone_h}</th><th>{l_val_h}</th></tr></thead>
    <tbody>{zone_rows}</tbody>
  </table>

  <h2>{sec3}</h2>
  <table>
    <tr><th>{l_mat}</th><td>{escape(mat_name)}<br><small>{escape(scope_label)}</small></td><th>{l_wall}</th><td>{cam_dict['wall_thickness_mm']} mm</td></tr>
    <tr><th>{l_boss}</th><td>{boss_val}</td><th>{l_wt}</th><td>{wt_val}</td></tr>
    <tr><th>{l_bio}</th><td>{escape(bio_note)}</td><th>{l_post}</th><td><ul>{post_li}</ul></td></tr>
  </table>

  <div class="sig">
    {decl}
  </div>
  <p style="margin-top:20px; font-size:11px; color:#64748b; text-align:center;">
    &copy; 2026 Deepak Kumar &bull; AiP Prosthetic Socket Platform
  </p>
</body>
</html>
"""
    html_path.write_text(html, encoding="utf-8")
    return html_path, json_path
