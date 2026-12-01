"""Bilingual (English / Italian) clinical, biomechanical, ISO 10328 / 10993, and EU MDR terminology."""

from __future__ import annotations

from typing import Literal

SupportedLang = Literal["en", "it"]


def normalize_lang(lang: str | None) -> SupportedLang:
    return "it" if (lang or "").lower().startswith("it") else "en"


LANDMARK_LABELS_IT: dict[str, tuple[str, str]] = {
    "MPT": ("Tendine Rotuleo (MPT)", "Tendine rotuleo medio (barra di carico primaria)"),
    "Patella": ("Rotula", "Apice / margine inferiore della rotula"),
    "Tibial Tubercle": ("Tuberosità Tibiale", "Tuberosità tibiale anteriore"),
    "Tibial Crest": ("Cresta Tibiale", "Cresta tibiale anteriore (diafisi)"),
    "Fibular Head": ("Testa del Perone", "Capitello fibulare laterale (scarico obbligatorio)"),
    "Distal Fibula": ("Perone Distale", "Estremità distale di resezione del perone"),
    "Distal Tibia": ("Tibia Distale", "Margine antero-inferiore della tibia distale"),
    "Popliteal Fossa": ("Fossa Poplitea", "Depressione poplitea posteriore (controspinta)"),
    "Distal End": ("Apice Distale", "Estremità distale del moncone"),
    "Ischial Tuberosity": ("Tuberosità Ischiatica", "Tipo A: Mensola ischiatica palpata"),
    "Greater Trochanter": ("Grande Trocantere", "Tipo A: Prominenza laterale del grande trocantere"),
    "Scarpas Triangle": ("Triangolo di Scarpa", "Tipo A: Triangolo femorale antero-mediale"),
    "Femur Axis Proximal": ("Asse Femore Prossimale", "Tipo G: Riferimento prossimale asse femorale"),
    "Brim Medial": ("Bordo Mediale", "Tipo B: Linea di taglio mediale adduttori"),
    "Brim Lateral": ("Bordo Laterale", "Tipo B: Linea di taglio laterale trocanterica"),
    "Brim Anterior": ("Bordo Anteriore", "Tipo B: Linea di taglio anteriore prossimale"),
    "Brim Posterior": ("Bordo Posteriore", "Tipo B: Mensola ischiatica posteriore"),
}

ZONE_LABELS_IT: dict[str, str] = {
    "pt_bar_indent_mm": "Barra Tendine Rotuleo (PT)",
    "fibular_head_relief_mm": "Scarico Testa del Perone",
    "tibial_crest_relief_mm": "Scarico Cresta Tibiale",
    "distal_end_relief_mm": "Scarico Estremità Distale",
    "popliteal_compression_mm": "Compressione Fossa Poplitea",
    "paratibial_compression_mm": "Compressione Alette Paratibiali",
    "supracondylar_carve_mm": "Presa Sovracondiloidea",
    "global_ply_reduction_pct": "Riduzione Circonferenziale Calza",
    "ischial_containment_mm": "Contenimento Ischiatico / Blocco Ramo",
    "scarpa_compression_mm": "Compressione Triangolo di Scarpa",
    "greater_trochanter_relief_mm": "Scarico Grande Trocantere",
    "lateral_femoral_compression_mm": "Supporto Diafisi Femorale Laterale",
}

MATERIAL_IT: dict[str, dict[str, object]] = {
    "mjf_pa12": {
        "name": "Stampa 3D HP MJF — Nylon PA12",
        "iso_note": "HP MJF PA12 richiede spessore uniforme >= 6,0 mm con boccola distale raccordata a 4 fori e 4 canali di rinforzo a T.",
        "biocompatibility_note": "Nylon HP 3D HR PA12 conforme a ISO 10993-5 / 10993-10 per contatto cutaneo prolungato dopo depolveratura e levigatura chimica a vapore.",
        "post_processing_steps": [
            "Depolveratura completa con microsfere e aria compressa di cavità interna e 4 canali a T M6",
            "Levigatura chimica a vapore (vapor smoothing) per sigillare microporosità contro sudore e batteri",
            "Verifica serraggio boccola piramidale in titanio a 4 fori e controllo spessore con calibro",
        ],
    },
    "fdm_pla": {
        "name": "Stampa 3D FDM — PLA Rinforzato (Infill 40%, Invaso di Prova)",
        "iso_note": "I test ISO 10328 su invasi di prova FDM PLA richiedono spessore >= 7,0 mm, infill giroide 40% e strati da 0,4 mm (uso diagnostico; fatica FDM non rinforzata dopo ~1-2 anni).",
        "biocompatibility_note": "Solo per invaso diagnostico di prova (Check Socket): indossare sempre sopra cuffia/liner medicale validata; non idoneo a uso definitivo pluriennale.",
        "post_processing_steps": [
            "Rimozione supporti prossimali e sbavatura accurata del bordo",
            "Verifica piastra distale M6 a 4 fori e rondelle in acciaio contro creep compressivo",
            "Levigatura/sigillatura superficie interna e consegna solo per prova clinica supervisionata",
        ],
    },
    "cf_reinforced": {
        "name": "Stampa in Fibra di Carbonio Continua (VA-MADE)",
        "iso_note": "Il rinforzo continuo in fibra di carbonio raggiunge la classe ISO 10328 P6 (>125 kg) e 3.000.000 cicli di fatica con parete >= 5,0 mm.",
        "biocompatibility_note": "Matrice PA11/PA12 con fibra continua di carbonio; biocompatibile dopo depolveratura e sigillatura protettiva a norma ISO 10993.",
        "post_processing_steps": [
            "Sigillatura delle transizioni fibra di carbonio/nylon con vernice biocompatibile",
            "Sbavatura e controllo planarità sede boccola piramidale a 4 fori",
            "Prova di carico statico pre-consegna definitiva al paziente",
        ],
    },
    "cnc_carve": {
        "name": "Fresatura CNC Poliuretano -> Laminazione Carbonio / Termoplastico",
        "iso_note": "Esporta un modello positivo rettificato a tenuta stagna (con mandrino prossimale) per laminazione in carbonio o termoformatura sottovuoto.",
        "biocompatibility_note": "Modello positivo per termoformatura medicale (PETG/PP) o laminazione pre-impregnata certificata.",
        "post_processing_steps": [
            "Fresatura blocco positivo e raccordo fine delle zone anatomiche",
            "Termoformatura o laminazione in fibra di carbonio/acrilico medicale",
            "Finitura svaso prossimale e montaggio boccola piramidale distale",
        ],
    },
}

SYMPTOMS_IT: dict[str, str] = {
    "distal_end_pain": "Dolore all'apice distale / contatto eccessivo sul fondo",
    "low_scarpa_pressure": "Bassa pressione sul triangolo di Scarpa / anteriore prossimale",
    "fibular_head_hotspot": "Picco di pressione sulla testa del perone laterale",
    "tibial_crest_erythema": "Eritema cutaneo / attrito sulla cresta tibiale anteriore",
    "pistoning_or_loose_fit": "Sfilamento (pistoning) o movimento verticale in fase di oscillazione",
    "popliteal_pinch": "Pizzicamento posteriore popliteo in flessione da seduto",
    "lateral_trochanter_pain": "Irritazione laterale sul grande trocantere",
    "perineal_pinch": "Impingement mediale prossimale sul ramo ischio-pubico",
    "volume_atrophy_drift": "Riduzione progressiva del volume del moncone (>10 calze necessarie)",
}

ISO_CLASS_LABELS_IT: dict[str, str] = {
    "P3": "P3 (<= 60 kg)",
    "P4": "P4 (<= 80 kg)",
    "P5": "P5 (<= 100 kg)",
    "P6": "P6 (> 100 kg)",
}

SUSPENSION_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "pin": "Distal Locking Pin",
        "suction": "Passive Suction",
        "vacuum": "Elevated Vacuum",
        "supracondylar": "Supracondylar Suspension",
        "lanyard": "Lanyard / Strap",
    },
    "it": {
        "pin": "Perno Distale (Locking Pin)",
        "suction": "Sottovuoto Passivo (Suction)",
        "vacuum": "Vacuum Attivo (Elevated)",
        "supracondylar": "Sospensione Sovracondiloidea",
        "lanyard": "Lanyard / Cordino",
    },
}

ETIOLOGY_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "trauma": "Trauma",
        "vascular": "Vascular / Dysvascular",
        "congenital": "Congenital",
        "oncology": "Oncology",
        "infection": "Infection",
    },
    "it": {
        "trauma": "Traumatica",
        "vascular": "Vascolare / Disvascolare",
        "congenital": "Congenita",
        "oncology": "Oncologica",
        "infection": "Infettiva",
    },
}

TISSUE_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "firm": "Firm / Bony",
        "moderate": "Moderate Soft Tissue",
        "compliant": "Compliant / Redundant",
    },
    "it": {
        "firm": "Tonico / Osseo",
        "moderate": "Moderato",
        "compliant": "Cedevole / Abbondante",
    },
}

AI_TIER_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "tier0_rules": "Tier 0 Parametric Clinical Rules",
        "tier1_pca_adm": "Tier 1 Prosthetist PCA + ADM",
        "tier2_bayesian_ssm": "Tier 2 Multi-Site Bayesian SSM",
    },
    "it": {
        "tier0_rules": "Livello 0 — Regole Cliniche Parametriche",
        "tier1_pca_adm": "Livello 1 — PCA + ADM del Tecnico",
        "tier2_bayesian_ssm": "Livello 2 — SSM Bayesiano Multi-Centro",
    },
}

SIDE_LABELS: dict[str, dict[str, str]] = {
    "en": {"L": "Left (L)", "R": "Right (R)"},
    "it": {"L": "Sinistro (L)", "R": "Destro (R)"},
}

CLINICAL_SCOPE_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "definitive": "Definitive Socket (Daily Ambulation)",
        "check_trial": "Diagnostic Check / Trial Socket Only",
        "mold": "Positive Tooling Mold (For Lamination/Thermoforming)",
    },
    "it": {
        "definitive": "Invaso Definitivo (Uso Quotidiano)",
        "check_trial": "Solo Invaso Diagnostico di Prova (Check Socket)",
        "mold": "Modello Positivo Fresato (Per Laminazione / Termoformatura)",
    },
}
