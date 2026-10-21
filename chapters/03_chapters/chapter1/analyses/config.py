"""Shared constants, paths, palettes, and figure specifications for Chapter 1."""

from pathlib import Path

# ---------------------------------------------------------------------------
# Paths (relative to analyses/ directory; notebooks run from analyses/)
# ---------------------------------------------------------------------------
ANALYSES_DIR = Path(__file__).resolve().parent
CHAPTER_DIR = ANALYSES_DIR.parent
IMAGE_DIR = CHAPTER_DIR / "image"

_CANDIDATE_DATA_DIRS = [
    Path("data/chapter1/GWAS-LASV/raw/mysql"),
    CHAPTER_DIR / "../../../data/chapter1/GWAS-LASV/raw/mysql",
]
DATA_DIR = next((p.resolve() for p in _CANDIDATE_DATA_DIRS if p.exists()), None)

SUPPLEMENTARY_XLS_PATH = (
    CHAPTER_DIR / "../../../data/chapter1/LVE-BE001-DATABASE"
    "/LVE_BE001-supplementary/ordered_xlsx/all_excels_raw"
    "/ITH all years_15042020_1.xls"
)

COLUMN_EXPLANATIONS_PATH = (
    CHAPTER_DIR / "../../../data/chapter1/LVE-BE001-DATABASE"
    "/LVE_BE001-supplementary/table_annotations/immuno_patho_selection"
    "/merged-Col-explanations.tsv"
)

SYMPTOMS_CSV_PATH = (
    CHAPTER_DIR / "../../../data/chapter1/GWAS-LASV/raw/mysql/symptomsBinary.csv"
)

# ---------------------------------------------------------------------------
# Time-to-event bounds (days)
# ---------------------------------------------------------------------------
TIME_TO_EVENT_MIN = 0
TIME_TO_EVENT_MAX = 100

# ---------------------------------------------------------------------------
# Raw column names from the database
# ---------------------------------------------------------------------------
HEMA_COLS_RAW = (
    "hla gra gra_perc hct hgb lym lym_perc mch mchc mcv "
    "mon mon_perc mpv pct pdw plt rbc rdw wbc"
).split()

BIOCHEM_COLS_RAW = (
    "adamts13 aHL_29_IFN_g1 aHM_CSF alb amy at_III baff bun cfh cre crp "
    "d_dimer egf ferritin fibrinogen fractalkine gab gcsf glucose gmcsf "
    "got gpt gro ifn_a2 ifn_beta ifn_y il_10 il_12p40 il_12p70 il_1a il_1b "
    "il_1ra il_2 il_4 il_5 il_6 il_8 ip_10 l_selectin ldh mcp_1 mcp_2 "
    "mcp_3 mip_1a mip_1b p_selectin pai_1 pecam_1 pfa_cxcl4 rantes saa "
    "scD40L se_selectin sfas sfasl sicam_1 sil_1RII sil_2ra stnf_r1 "
    "stnf_r2 svcam_1 svegfr_1 svegfr_2 svegfr_3 t_cho t_pro tbil "
    "thrombomodulin tissue_factor tnfa tpa TPO trail vegf vwf"
).split()

# Mapping from raw database column names to standard clinical abbreviations
CLINICAL_RENAMES = {
    "got": "AST",
    "gpt": "ALT",
    "cre": "creatinine",
    "plt": "platelets",
    "wbc": "WBC",
}

# ---------------------------------------------------------------------------
# Plot aesthetics
# ---------------------------------------------------------------------------
PALETTE_OUTCOME = {"ALIVE": "#4c72a5", "DEAD": "#48a365"}
PALETTE_GROUPS = {
    "Diagnostic": "#d0694a",
    "Pathogenesis": "#e1c72f",
}
# Neutral accent for non-outcome plots (trend lines, CFR bars, map fills)
COLOR_ACCENT = "#77bedb"       # muted purple — distinct from outcome & group palettes
COLOR_NEUTRAL = "#555555"      # dark grey for annotations, strip plots

OUTCOME_ORDER = ["ALIVE", "DEAD"]

PREVIEW_DPI = 50  # DPI for quick previews in notebooks; use 300 for final figures
SAVE_DPI = 300   # DPI for saved figures (300 is standard for publication quality)

# Pre-specified presentation-time predictors for the mortality model. These pass an
# explicit screen: recorded at/before presentation, reliably codable, available at
# scale in the diagnostic cohort, and clinically interpretable. State is deliberately
# excluded from the model (a referral/catchment artefact, not bedside-actionable; kept
# only as an auxiliary variable for imputation and for descriptive geography). Year,
# symptoms, occupation, and laboratory markers are excluded; see chapter Methods.
MODEL_PREDICTORS = ["age", "ct_gpc", "gender_clean", "days_since_onset"]

# Variables pulled for the diagnostic-cohort analyses (predictors + outcome + auxiliary
# fields used for imputation, descriptives, and the dropped survival check).
PRIMARY_DIAGNOSTIC_VARS = ["age", "ct_gpc", "gender_clean", "outcome", "days_since_onset", "state", "dateOfDischarge"]

FIGURE_FORMATS = ("png", "pdf")

SNS_RC = {
    "figure.dpi": 300,
    "savefig.dpi": 300,
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "axes.titlesize": 12,
    "axes.titleweight": "bold",
    "axes.labelsize": 11,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": False,
    "legend.frameon": False,
}


# ---------------------------------------------------------------------------
# Print-size figures (J-FIG-01). The text block is 341.4 pt (4.74 in) wide, so a figure
# drawn TEXT_WIDTH_IN wide prints at 1:1 and its fonts keep the size set here.
# ---------------------------------------------------------------------------
TEXT_WIDTH_IN = 4.74
PRINT_RC = {
    "font.size": 6.5,
    "axes.titlesize": 7,
    "axes.labelsize": 6.5,
    "xtick.labelsize": 6,
    "ytick.labelsize": 6,
    "legend.fontsize": 6,
    "axes.linewidth": 0.6,
    "xtick.major.width": 0.5,
    "ytick.major.width": 0.5,
    "xtick.major.size": 2.5,
    "ytick.major.size": 2.5,
    "lines.linewidth": 1.0,
    "patch.linewidth": 0.5,
}
