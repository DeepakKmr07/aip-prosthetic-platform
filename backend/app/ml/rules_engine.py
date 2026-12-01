"""Tier 0 clinical rule predictor and Propositional Logic troubleshooting engine."""

from __future__ import annotations

from typing import Any, Literal

from app.geometry.rectification import get_default_alignment, get_default_trimline, get_zone_specs
from app.i18n import normalize_lang


def propose_tier0_params(case_meta: dict[str, Any], lang: str = "en") -> dict[str, Any]:
    """Generate transparent, evidence-grounded parametric socket rectifications (Tier 0)."""
    loc = normalize_lang(lang)
    level: Literal["tt", "tf"] = case_meta.get("amputation_level", "tt")
    etiology = case_meta.get("etiology", "trauma")
    tissue = case_meta.get("soft_tissue_profile", "moderate")
    suspension = case_meta.get("suspension_type", "suction")
    months = int(case_meta.get("time_since_amputation_months", 18))
    k_level = case_meta.get("activity_k_level", "K3")

    specs = get_zone_specs(level)
    zones = {k: float(v["default"]) for k, v in specs.items()}
    alignment = get_default_alignment(level)
    trimline = get_default_trimline(level)
    rationale: list[str] = []

    if level == "tt":
        if etiology == "vascular":
            zones["pt_bar_indent_mm"] = -3.2
            zones["fibular_head_relief_mm"] = 4.5
            zones["tibial_crest_relief_mm"] = 3.5
            zones["distal_end_relief_mm"] = 4.0
            zones["global_ply_reduction_pct"] = 2.0
            rationale.append(
                "Eziologia vascolare: compressione barra PT ridotta (-3.2 mm) e maggiori scarichi ossei/distali."
                if loc == "it"
                else "Vascular etiology: reduced PT bar compression (-3.2 mm) and elevated bony/distal relief."
            )
        elif tissue == "compliant" and months >= 12:
            zones["pt_bar_indent_mm"] = -5.5
            zones["popliteal_compression_mm"] = -4.5
            zones["global_ply_reduction_pct"] = 4.0
            rationale.append(
                "Tessuti molli maturi e cedevoli: riduzione circonferenziale 4.0% e carico PT/popliteo più deciso."
                if loc == "it"
                else "Mature compliant soft tissue: firmer global ply compression (4.0%) and PT/popliteal lock."
            )
        elif tissue == "firm":
            zones["fibular_head_relief_mm"] = 4.0
            zones["tibial_crest_relief_mm"] = 3.2
            zones["global_ply_reduction_pct"] = 2.2
            rationale.append(
                "Moncone tonico/osseo: scarichi anteriori/laterali protettivi con riduzione calza moderata (2.2%)."
                if loc == "it"
                else "Firm/bony limb profile: protective anterior/lateral reliefs with gentler 2.2% ply scaling."
            )

        if suspension in ("suction", "vacuum"):
            zones["supracondylar_carve_mm"] = -0.5
            trimline["anterior_height_pct"] = 89.0
            trimline["medial_height_pct"] = 85.0
            trimline["lateral_height_pct"] = 85.0
            rationale.append(
                f"Sospensione {suspension}: bordo sovracondiloideo ribassato e presa epicondiloidea minima."
                if loc == "it"
                else f"{suspension.title()} suspension: lowered supracondylar trimline and minimal supra-condylar carve."
            )
        elif suspension == "supracondylar":
            zones["supracondylar_carve_mm"] = -3.5
            trimline["medial_height_pct"] = 93.0
            trimline["lateral_height_pct"] = 93.0
            rationale.append(
                "Sospensione sovracondiloidea: alette M/L rialzate (93%) e presa epicondiloidea -3.5 mm."
                if loc == "it"
                else "Supracondylar suspension: raised M/L wings (93%) and -3.5 mm epicondylar grip."
            )

        if k_level == "K4":
            alignment["flexion_deg"] = 10.0
    else:
        if etiology == "vascular":
            zones["ischial_containment_mm"] = -3.8
            zones["scarpa_compression_mm"] = -3.0
            zones["greater_trochanter_relief_mm"] = 4.2
            zones["global_ply_reduction_pct"] = 2.8
            rationale.append(
                "Profilo TF vascolare: pressione su Scarpa/ramo moderata con scarico trocanterico +4.2 mm."
                if loc == "it"
                else "Vascular TF profile: moderated Scarpa/ramus pressure with +4.2 mm trochanteric relief."
            )
        elif tissue == "compliant":
            zones["ischial_containment_mm"] = -5.8
            zones["scarpa_compression_mm"] = -4.8
            zones["lateral_femoral_compression_mm"] = -3.8
            zones["global_ply_reduction_pct"] = 5.2
            rationale.append(
                "Tessuti molli TF cedevoli: riduzione circonferenziale 5.2% e stabilizzazione femorale laterale."
                if loc == "it"
                else "Compliant TF soft tissue: 5.2% circumferential compression & firm lateral femoral stabilization."
            )

        if suspension == "vacuum":
            trimline["posterior_height_pct"] = 78.0
            trimline["medial_height_pct"] = 80.0
            rationale.append(
                "Assetto sub-ischiatico/vacuum: bordi prossimali posteriore/mediale ribassati per escursione da seduto."
                if loc == "it"
                else "Subischial/vacuum preference: lowered proximal posterior/medial trimlines for seated ROM."
            )

    if not rationale:
        rationale.append(
            "Modello clinico di riferimento calibrato sui dati anamnestici del paziente."
            if loc == "it"
            else "Standard evidence-based baseline template calibrated to patient intake metadata."
        )

    return {
        "zone_params": {k: round(v, 2) for k, v in zones.items()},
        "alignment_params": alignment,
        "trimline_params": trimline,
        "rationale": rationale,
    }


PROPOSITIONAL_SYMPTOMS: dict[str, dict[str, Any]] = {
    "distal_end_pain": {
        "label": "Distal residual limb end pain / bottoming out",
        "levels": ["tt", "tf"],
    },
    "low_scarpa_pressure": {
        "label": "Low Scarpa's triangle / proximal anterior pressure",
        "levels": ["tf"],
    },
    "fibular_head_hotspot": {
        "label": "Lateral fibular head pressure hotspot",
        "levels": ["tt"],
    },
    "tibial_crest_erythema": {
        "label": "Anterior tibial crest redness / skin shear",
        "levels": ["tt"],
    },
    "pistoning_or_loose_fit": {
        "label": "Pistoning / vertical motion during swing phase",
        "levels": ["tt", "tf"],
    },
    "popliteal_pinch": {
        "label": "Posterior knee / popliteal crease pinching when sitting",
        "levels": ["tt"],
    },
    "lateral_trochanter_pain": {
        "label": "Greater trochanter lateral irritation",
        "levels": ["tf"],
    },
    "perineal_pinch": {
        "label": "Medial proximal ramus / adductor impingement",
        "levels": ["tf"],
    },
    "volume_atrophy_drift": {
        "label": "Progressive daily limb shrinkage (>10 ply socks needed)",
        "levels": ["tt", "tf"],
    },
}


def diagnose_and_recommend(
    amputation_level: Literal["tt", "tf"],
    symptoms: list[str],
    current_zone_params: dict[str, float] | None = None,
    lang: str = "en",
) -> list[dict[str, Any]]:
    """Evaluate propositional causal rules mapping clinical symptoms to targeted CAD modifications."""
    loc = normalize_lang(lang)
    sym_set = set(symptoms)
    advice: list[dict[str, Any]] = []
    cur = current_zone_params or {}

    def _add(rule_id: str, title_en: str, title_it: str, diag_en: str, diag_it: str, deltas: dict[str, float], priority: str):
        advice.append({
            "rule_id": rule_id,
            "title": title_it if loc == "it" else title_en,
            "diagnosis": diag_it if loc == "it" else diag_en,
            "suggested_deltas": deltas,
            "priority": priority,
        })

    if amputation_level == "tf" and "distal_end_pain" in sym_set and "low_scarpa_pressure" in sym_set:
        _add(
            "TF-CAUSAL-01",
            "Proximal Brim Suspension Deficit (Do NOT Lengthen Socket)",
            "Deficit di Sospensione Prossimale (NON Allungare l'Invaso)",
            "Distal end pain combined with low Scarpa's triangle pressure indicates vertical limb settling due to inadequate proximal lock rather than insufficient socket length.",
            "Il dolore distale associato a bassa pressione sul triangolo di Scarpa indica scivolamento assiale per insufficiente tenuta prossimale, non lunghezza insufficiente dell'invaso.",
            {"ischial_containment_mm": -1.5, "scarpa_compression_mm": -1.5},
            "high",
        )
    elif "distal_end_pain" in sym_set:
        _add(
            "GEN-DISTAL-02",
            "Distal End Axial Overload",
            "Sovraccarico Assiale all'Apice Distale",
            "Elevated distal contact pressure without proximal loosening suggests localized distal bone relief is insufficient.",
            "Pressione distale elevata senza allentamento prossimale indica uno scarico osseo distale insufficiente.",
            {"distal_end_relief_mm": 2.0},
            "high",
        )

    if amputation_level == "tt" and "fibular_head_hotspot" in sym_set:
        _add(
            "TT-RELIEF-01",
            "Fibular Head Compression / Common Peroneal Risk",
            "Compressione Testa del Perone / Rischio Nervo Peroneo",
            "Localized pressure over the fibular neck risks peroneal nerve irritation; expand lateral relief pocket.",
            "Pressione localizzata sul collo del perone con rischio irritazione del nervo peroneo; ampliare lo scarico laterale.",
            {"fibular_head_relief_mm": 2.0},
            "high",
        )

    if amputation_level == "tt" and "tibial_crest_erythema" in sym_set:
        _add(
            "TT-RELIEF-02",
            "Anterior Tibial Crest Shear",
            "Taglio e Attrito sulla Cresta Tibiale Anteriore",
            "Erythema along the anterior tibial ridge indicates peak sagittal shear during terminal stance/heel strike.",
            "Eritema lungo il margine tibiale anteriore indica picchi di taglio sagittale in appoggio; aumentare scarico anteriore.",
            {"tibial_crest_relief_mm": 1.5, "popliteal_compression_mm": -0.8},
            "medium",
        )

    if "pistoning_or_loose_fit" in sym_set:
        if amputation_level == "tt":
            _add(
                "TT-FIT-03",
                "Swing-Phase Pistoning & Low Interface Tension",
                "Sfilamento (Pistoning) in Oscillazione e Bassa Tenuta",
                "Low normal pressure with relative limb motion signals loose fit; tighten circumferential ply reduction and supracondylar/PT grip.",
                "Bassa pressione e movimento relativo segnalano invaso ampio; aumentare la riduzione circonferenziale e la presa sovracondiloidea.",
                {"global_ply_reduction_pct": 1.0, "supracondylar_carve_mm": -1.2},
                "high",
            )
        else:
            _add(
                "TF-FIT-03",
                "Femoral Pistoning / Lateral Drift",
                "Pistoning Femorale / Deriva Laterale",
                "Relative motion during swing requires firmer lateral femoral control and circumferential soft-tissue preload.",
                "Il movimento relativo in oscillazione richiede maggiore controllo femorale laterale e precarico circonferenziale.",
                {"global_ply_reduction_pct": 1.0, "lateral_femoral_compression_mm": -1.5},
                "high",
            )

    if amputation_level == "tt" and "popliteal_pinch" in sym_set:
        _add(
            "TT-BRIM-04",
            "Posterior Trimline / Popliteal Impingement",
            "Impingement Posteriore / Fossa Poplitea",
            "Posterior flexion pinching requires softening popliteal shelf compression and lowering the posterior brim by ~4%.",
            "Il pizzicamento posteriore in flessione richiede di ridurre la spinta poplitea e abbassare il bordo posteriore di ~4%.",
            {"popliteal_compression_mm": 1.5, "trimline_posterior_delta_pct": -4.0},
            "medium",
        )

    if amputation_level == "tf" and "lateral_trochanter_pain" in sym_set:
        _add(
            "TF-RELIEF-04",
            "Greater Trochanter Lateral Pressure",
            "Pressione Laterale sul Grande Trocantere",
            "Excessive lateral proximal wall compression over the greater trochanter.",
            "Eccessiva compressione della parete laterale prossimale sul grande trocantere.",
            {"greater_trochanter_relief_mm": 2.0},
            "medium",
        )

    if amputation_level == "tf" and "perineal_pinch" in sym_set:
        _add(
            "TF-BRIM-05",
            "Medial Proximal Ramus Impingement",
            "Impingement Mediale sul Ramo Ischio-Pubico",
            "Lower medial proximal trimline slightly and ease ischial containment edge.",
            "Abbassare lievemente il bordo mediale prossimale e addolcire il contenimento ischiatico.",
            {"ischial_containment_mm": 1.2, "trimline_medial_delta_pct": -3.0},
            "medium",
        )

    if "volume_atrophy_drift" in sym_set:
        cur_ply = float(cur.get("global_ply_reduction_pct", 3.0))
        nxt_ply = min(cur_ply + 1.5, 9.0)
        _add(
            "PMCF-VOL-06",
            "Post-Amputation Volume Atrophy Exceeding MDC",
            "Atrofia Volumetrica Oltre Soglia MDC (3.53%)",
            f"Recommend stepping global ply reduction from {cur_ply:.1f}% to {nxt_ply:.1f}% or enabling an adjustable volume panel with hard geometric travel stops.",
            f"Si consiglia di portare la riduzione circonferenziale da {cur_ply:.1f}% a {nxt_ply:.1f}% o attivare un pannello regolabile con finecorsa meccanici.",
            {"global_ply_reduction_pct": 1.5},
            "medium",
        )

    if not advice:
        _add(
            "CLINICAL-OK",
            "No Urgent Corrective Override Triggered",
            "Nessuna Correzione Urgente Richiesta",
            "Continue monitoring Socket Comfort Score (SCS) and longitudinal volume drift at scheduled PMCF intervals.",
            "Proseguire il monitoraggio di Socket Comfort Score (SCS) e deriva volumetrica agli intervalli PMCF programmati.",
            {},
            "low",
        )

    return advice
