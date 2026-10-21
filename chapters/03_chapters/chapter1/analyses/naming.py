"""Biochemical and clinical variable display-name mapping.

Every plot axis/title should use ``display_name(col)`` instead of raw column
names so that figures show full, reader-friendly labels.
"""

import re
import pandas as pd

from .config import COLUMN_EXPLANATIONS_PATH

# ---------------------------------------------------------------------------
# Hardcoded display names (highest priority, always available)
# ---------------------------------------------------------------------------
DISPLAY_NAMES: dict[str, str] = {
    # Clinical renames (post-data_loader renaming)
    "AST": "Aspartate aminotransferase (AST)",
    "ALT": "Alanine aminotransferase (ALT)",
    "creatinine": "Creatinine",
    "platelets": "Platelet count",
    "WBC": "White blood cell count",
    # Hematology
    "hla": "Human leukocyte antigen",
    "gra": "Granulocytes",
    "gra_perc": "Granulocytes (%)",
    "hct": "Hematocrit",
    "hgb": "Hemoglobin",
    "lym": "Lymphocytes",
    "lym_perc": "Lymphocytes (%)",
    "mch": "Mean cell hemoglobin",
    "mchc": "Mean cell hemoglobin concentration",
    "mcv": "Mean corpuscular volume",
    "mon": "Monocytes",
    "mon_perc": "Monocytes (%)",
    "mpv": "Mean platelet volume",
    "pct": "Procalcitonin",
    "pdw": "Platelet distribution width",
    "rbc": "Red blood cell count",
    "rdw": "Red cell distribution width",
    # Biochemistry / immunology
    "adamts13": "Von Willebrand factor-cleaving protease (ADAMTS13)",
    "aHL_29_IFN_g1": "Interferon lambda 1",
    "aHM_CSF": "Macrophage colony-stimulating factor (M-CSF)",
    "alb": "Albumin",
    "amy": "Amylase",
    "at_III": "Antithrombin III",
    "baff": "B-cell activating factor (BAFF)",
    "bun": "Blood urea nitrogen (BUN)",
    "cfh": "Complement factor H",
    "crp": "C-reactive protein (CRP)",
    "d_dimer": "D-dimer",
    "egf": "Epidermal growth factor (EGF)",
    "ferritin": "Ferritin",
    "fibrinogen": "Fibrinogen",
    "fractalkine": "Fractalkine",
    "gab": "Gamma-aminobutyric acid",
    "gcsf": "Granulocyte colony-stimulating factor (G-CSF)",
    "glucose": "Glucose",
    "gmcsf": "Granulocyte-macrophage colony-stimulating factor (GM-CSF)",
    "gro": "Neutrophil-activating protein 3 (GRO)",
    "ifn_a2": "Interferon alpha 2",
    "ifn_beta": "Interferon beta",
    "ifn_y": "Interferon gamma",
    "il_10": "Interleukin 10 (IL-10)",
    "il_12p40": "Interleukin 12 subunit beta (IL-12p40)",
    "il_12p70": "Interleukin 12 heterodimer (IL-12p70)",
    "il_1a": "Interleukin 1 alpha (IL-1\u03b1)",
    "il_1b": "Interleukin 1 beta (IL-1\u03b2)",
    "il_1ra": "Interleukin 1 receptor antagonist (IL-1RA)",
    "il_2": "Interleukin 2 (IL-2)",
    "il_4": "Interleukin 4 (IL-4)",
    "il_5": "Interleukin 5 (IL-5)",
    "il_6": "Interleukin 6 (IL-6)",
    "il_8": "Interleukin 8 (IL-8)",
    "ip_10": "Interferon gamma-induced protein 10 (IP-10)",
    "l_selectin": "L-Selectin",
    "ldh": "Lactate dehydrogenase (LDH)",
    "mcp_1": "Monocyte chemoattractant protein 1 (MCP-1)",
    "mcp_2": "Monocyte chemoattractant protein 2 (MCP-2)",
    "mcp_3": "Monocyte chemoattractant protein 3 (MCP-3)",
    "mip_1a": "Macrophage inflammatory protein 1 alpha (MIP-1\u03b1)",
    "mip_1b": "Macrophage inflammatory protein 1 beta (MIP-1\u03b2)",
    "p_selectin": "Soluble P-Selectin",
    "pai_1": "Plasminogen activator inhibitor 1 (PAI-1)",
    "pecam_1": "Platelet endothelial cell adhesion molecule (PECAM-1)",
    "pfa_cxcl4": "Platelet factor 4 (PF4/CXCL4)",
    "rantes": "Chemokine (C-C motif) ligand 5 (RANTES)",
    "saa": "Serum amyloid A",
    "scD40L": "Soluble CD40 ligand",
    "se_selectin": "Soluble E-Selectin",
    "sfas": "Soluble apoptosis antigen 1 (sFas)",
    "sfasl": "Soluble FAS ligand",
    "sicam_1": "Soluble intercellular adhesion molecule 1 (sICAM-1)",
    "sil_1RII": "Soluble interleukin 1 receptor type II (sIL-1RII)",
    "sil_2ra": "Soluble IL-2 receptor alpha chain (sIL-2R\u03b1)",
    "stnf_r1": "Soluble TNF receptor 1 (sTNFR-1)",
    "stnf_r2": "Soluble TNF receptor 2 (sTNFR-2)",
    "svcam_1": "Soluble vascular cell adhesion molecule 1 (sVCAM-1)",
    "svegfr_1": "Soluble VEGF receptor 1 (sVEGFR-1)",
    "svegfr_2": "Soluble VEGF receptor 2 (sVEGFR-2)",
    "svegfr_3": "Soluble VEGF receptor 3 (sVEGFR-3)",
    "t_cho": "Total cholesterol",
    "t_pro": "Total protein",
    "tbil": "Total bilirubin",
    "thrombomodulin": "Soluble thrombomodulin",
    "tissue_factor": "Tissue factor",
    "tnfa": "Tumour necrosis factor alpha (TNF-\u03b1)",
    "tpa": "Tissue plasminogen activator (tPA)",
    "TPO": "Thrombopoietin (TPO)",
    "trail": "TNF-related apoptosis-inducing ligand (TRAIL)",
    "vegf": "Vascular endothelial growth factor (VEGF)",
    "vwf": "Von Willebrand factor (vWF)",
    # Core clinical variables
    "ct_gpc": "CT value (GPC)",
    "ct_l": "CT value (L-segment)",
    "age": "Age (years)",
    "gender": "Sex",
    "gender_clean": "Sex",
    "state": "State of origin",
    "time_to_event": "Time to event (days)",
    "days_since_onset": "Days since symptom onset",
    "dateOfDischarge": "Date of outcome",
    "year": "Year of presentation",
}

# ---------------------------------------------------------------------------
# TSV fallback (loaded once at import time)
# ---------------------------------------------------------------------------
_TSV_NAMES: dict[str, str] = {}

try:
    _tsv = pd.read_csv(
        COLUMN_EXPLANATIONS_PATH,
        sep="\t",
        names=["abbreviation", "Complete Name", "description"],
        skiprows=1,
    )
    _TSV_NAMES = {
        re.sub(r"[-_ ]+", " ", str(k)).strip().upper(): str(v).strip()
        for k, v in _tsv.set_index("abbreviation")["Complete Name"].items()
        if pd.notna(v)
    }
except FileNotFoundError:
    pass


def display_name(col: str) -> str:
    """Return full display name for a column.

    Priority: hardcoded dict > TSV file > raw column name.
    """
    if col in DISPLAY_NAMES:
        return DISPLAY_NAMES[col]
    normalized = re.sub(r"[-_ ]+", " ", col.strip()).upper()
    if normalized in _TSV_NAMES:
        return _TSV_NAMES[normalized]
    return col
