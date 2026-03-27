"""Cohort construction and tier classification.

This module encapsulates all data loading, cleaning, and cohort filtering
logic that was previously in cells 3-4 and 19-20 of the monolithic notebook.
Every analysis notebook imports from here via ``get_analysis_ready()``.
"""

import re
import numpy as np
import pandas as pd

from .config import (
    DATA_DIR,
    SUPPLEMENTARY_XLS_PATH,
    SYMPTOMS_CSV_PATH,
    HEMA_COLS_RAW,
    BIOCHEM_COLS_RAW,
    CLINICAL_RENAMES,
    TIER_I_THRESHOLD,
    TIER_II_THRESHOLD,
    TIME_TO_EVENT_MIN,
    TIME_TO_EVENT_MAX,
)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _clean_lassa_id(x):
    """Normalise heterogeneous Lassa virus IDs to canonical format."""
    if pd.isna(x):
        return x
    x = str(x).upper()
    x = re.sub(r"[^A-Z0-9]+", "/", x)
    x = x.replace("LVL", "LV")

    match_year = re.search(r"(2011|2012|2013)\s*/?\s*LV\s*/?\s*(\d+).*", x)
    if match_year:
        year = str(int(match_year.group(1)[-2:]))
        num = str(int(match_year.group(2)))
        return f"{num}LV{year}"

    match_normal = re.search(r"(\d+)\s*/?\s*LV\s*/?\s*(\d+).*", x)
    if match_normal:
        part1 = str(int(match_normal.group(1)))
        part2 = str(int(match_normal.group(2)))
        return f"{part1}LV{part2}"

    return None


def _first_non_null(series: pd.Series):
    """Return the first non-null value, or NaN."""
    vals = series.dropna()
    return vals.iloc[0] if len(vals) else np.nan


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def load_raw_tables() -> dict[str, pd.DataFrame]:
    """Load all raw TSV/Excel source tables.

    Returns a dict with keys:
        supplementary_09_13, specimen_patient, ct_specimen,
        hematology, biomarker, symptoms
    """
    if DATA_DIR is None:
        raise FileNotFoundError("Could not locate raw MySQL TSV export directory.")

    # Supplementary 2009-2013 data
    supplementary = pd.read_excel(str(SUPPLEMENTARY_XLS_PATH))
    supplementary["lassaID"] = supplementary["LV_No"].apply(_clean_lassa_id)
    supplementary.rename(columns={"outcome": "outcome_unstandardised"}, inplace=True)
    supplementary = supplementary[
        ["lassaID", "date_Outcome", "date_Sampling", "outcome_unstandardised", "date_Onset"]
    ]

    # Main tables
    specimen_patient = pd.read_csv(DATA_DIR / "specimen_patient_view.tsv", sep="\t", low_memory=False)
    ct_specimen = pd.read_csv(DATA_DIR / "ct_specimen_view.tsv", sep="\t", low_memory=False)
    hematology = pd.read_csv(DATA_DIR / "hematology.tsv", sep="\t", low_memory=False)
    biomarker = pd.read_csv(DATA_DIR / "biomarkerBlood.tsv", sep="\t", low_memory=False)
    symptoms = pd.read_csv(str(SYMPTOMS_CSV_PATH), low_memory=False)

    return {
        "supplementary_09_13": supplementary,
        "specimen_patient": specimen_patient,
        "ct_specimen": ct_specimen,
        "hematology": hematology,
        "biomarker": biomarker,
        "symptoms": symptoms,
    }


def build_cohort(raw: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, list[str], list[str], list[str]]:
    """Merge all tables into the master specimen-level cohort.

    Returns
    -------
    cohort : DataFrame
        Specimen-level merged cohort (all study arms, all patients).
    hema_cols : list[str]
        Hematological column names (after clinical_renames).
    biochem_cols : list[str]
        Biochemical/immunological column names (after clinical_renames).
    symptom_cols : list[str]
        Binary symptom column names.
    """
    sp = raw["specimen_patient"].copy()
    ct = raw["ct_specimen"].copy()
    hema = raw["hematology"].copy()
    bio = raw["biomarker"].copy()
    symp = raw["symptoms"].copy()
    supp = raw["supplementary_09_13"]

    # ------------------------------------------------------------------
    # Merge supplementary 2009-2013 data
    # ------------------------------------------------------------------
    sp = sp.merge(supp, on="lassaID", how="left")
    for old_col, new_col in {
        "date_Outcome": "dateOfDischarge",
        "date_Sampling": "dateOfSampling",
        "outcome_unstandardised": "outcome",
        "date_Onset": "dateOfOnset",
    }.items():
        sp[new_col] = sp[new_col].fillna(sp[old_col])
    sp.drop(columns=["date_Outcome", "date_Sampling", "outcome_unstandardised", "date_Onset"], inplace=True)

    # ------------------------------------------------------------------
    # specimen_patient cleaning
    # ------------------------------------------------------------------
    for col in ["dateOfSampling", "dateOfOnset", "dateOfDischarge", "dateOfTreatment", "dateOfDiagnosticTest"]:
        if col in sp.columns:
            sp[col] = pd.to_datetime(sp[col], errors="coerce")

    for col in ["idSpecimen", "idPatients", "age"]:
        if col in sp.columns:
            sp[col] = pd.to_numeric(sp[col], errors="coerce")

    sp["age_group"] = pd.cut(
        sp["age"],
        bins=[0, 5, 15, 30, 50, 100],
        labels=["0\u20135", "6\u201315", "16\u201330", "31\u201350", ">50"],
        include_lowest=True,
    )

    sp["outcome"] = (
        sp["outcome"]
        .astype(str)
        .str.upper()
        .replace({
            "NAN": np.nan,
            "NOT ADM": "ALIVE", "DISH": "ALIVE", "DISCH": "ALIVE",
            "DAMA": "ALIVE", "TRANSFER": "ALIVE", "DISCHARGED": "ALIVE",
            "DEAD": "DEAD", "DIED": "DEAD",
        })
    )
    sp["event"] = (sp["outcome"] == "DEAD").astype(float)
    sp.loc[sp["outcome"].isna(), "event"] = np.nan

    sp["gender_clean"] = (
        sp["gender"].astype(str).str.upper()
        .replace({"NAN": np.nan, "MALE": "M", "FEMALE": "F"})
    )

    # time_to_event (discharge or death)
    sp["time_to_event"] = (sp["dateOfDischarge"] - sp["dateOfSampling"]).dt.days

     # FIX: filter to valid time_to_event range
    sp = sp[
        sp["time_to_event"].between(
            TIME_TO_EVENT_MIN, TIME_TO_EVENT_MAX, inclusive="both"
        )
        | sp["time_to_event"].isna()
    ].copy()


    # FIX: filter to valid days_since_onset range
    sp["days_since_onset"] = (sp["dateOfSampling"] - sp["dateOfOnset"]).dt.days
    sp = sp[
        sp["days_since_onset"].between(
            TIME_TO_EVENT_MIN, TIME_TO_EVENT_MAX, inclusive="both"
        )
        | sp["days_since_onset"].isna()
    ].copy()

    sp["state"] = (
        sp["state_FU"]
        .fillna(sp["state_diag"] if "state_diag" in sp.columns else np.nan)
        .str.upper()
        .replace({
            "FCT": "ABUJA FEDERAL CAPITAL TERRITORY",
            "ABUJA": "ABUJA FEDERAL CAPITAL TERRITORY",
            "FEDERAL CAPITAL TERRITORY": "ABUJA FEDERAL CAPITAL TERRITORY",
            "CALABAER": "CROSS RIVER",
        })
    )

    sp["year"] = sp["dateOfSampling"].dt.year

    # ------------------------------------------------------------------
    # CT specimen: filter valid, pivot to wide
    # ------------------------------------------------------------------
    ct = ct[ct["isCtValid"] == 1].copy()
    for col in ["idSpecimen", "ct"]:
        ct[col] = pd.to_numeric(ct[col], errors="coerce")

    ct_wide = ct.pivot_table(
        index="idSpecimen", columns="target", values="ct", aggfunc="min"
    ).rename(columns={"L": "ct_l", "GPC": "ct_gpc"})

    # ------------------------------------------------------------------
    # Coerce numeric columns in hematology and biomarker
    # ------------------------------------------------------------------
    hema_cols = [c for c in HEMA_COLS_RAW]
    biochem_cols = [c for c in BIOCHEM_COLS_RAW]

    for col in ["specimen_idSpecimen"] + [c for c in hema_cols if c in hema.columns]:
        hema[col] = pd.to_numeric(hema[col], errors="coerce")
    for col in ["specimen_idSpecimen"] + [c for c in biochem_cols if c in bio.columns]:
        bio[col] = pd.to_numeric(bio[col], errors="coerce")

    # ------------------------------------------------------------------
    # Symptoms
    # ------------------------------------------------------------------
    symp = symp.set_index("patients_idPatients").fillna(0)
    symptom_cols = symp.columns.tolist()

    # ------------------------------------------------------------------
    # Merge everything
    # ------------------------------------------------------------------
    cohort = (
        sp
        .merge(ct_wide, left_on="idSpecimen", right_index=True, how="left")
        .merge(
            hema.rename(columns=lambda x: x.replace("specimen_", "")),
            left_on="idSpecimen", right_on="idSpecimen", how="left",
        )
        .merge(
            bio.rename(columns=lambda x: x.replace("specimen_", "")),
            left_on="idSpecimen", right_on="idSpecimen", how="left",
        )
        .merge(
            symp.reset_index().rename(columns={"patients_idPatients": "idPatients"}),
            on="idPatients", how="left",
        )
    )

    # Apply clinical renames
    cohort.rename(
        columns={k: v for k, v in CLINICAL_RENAMES.items() if k in cohort.columns},
        inplace=True,
    )
    hema_cols = [CLINICAL_RENAMES.get(c, c) for c in hema_cols]
    biochem_cols = [CLINICAL_RENAMES.get(c, c) for c in biochem_cols]

    # Lassa-positive flag
    cohort["hasLassaPresent"] = (
        (cohort["hasLassaPresent"] == 1)
        | (cohort["ct_l"] < 45)
        | (cohort["ct_gpc"] < 45)
    ).astype(float)

    return cohort, hema_cols, biochem_cols, symptom_cols


def get_positive_diagnostic_cohort(cohort: pd.DataFrame) -> pd.DataFrame:
    """Lassa-positive AND studyOrigin == 'd' (diagnostic specimens only)."""
    return cohort[
        (cohort["hasLassaPresent"] == 1) & (cohort["studyOrigin"] == "d")
    ].copy()


def get_patient_level(cohort: pd.DataFrame) -> pd.DataFrame:
    """One row per Lassa-positive patient: first diagnostic specimen, known outcome.

    time_to_event is computed from dateOfSampling only (no fallback) and
    filtered to [0, 100] days.
    """
    positive = cohort[cohort["hasLassaPresent"] == 1].copy()
    patient_level = (
        positive
        .sort_values("dateOfSampling")
        .groupby("idPatients", as_index=False)
        .first()
    )
    patient_level = patient_level[patient_level["outcome"].isin(["ALIVE", "DEAD"])].copy()

    return patient_level


def get_pathogenesis_cohort(cohort: pd.DataFrame) -> pd.DataFrame:
    """All specimens from Lassa-positive patients who have at least one
    studyOrigin == 'p' specimen, with known outcome."""
    patho_patients = cohort.loc[
        (cohort["studyOrigin"] == "p") & (cohort["hasLassaPresent"] == 1),
        "idPatients",
    ].unique()
    patho = cohort[
        (cohort["idPatients"].isin(patho_patients))
        & (cohort["hasLassaPresent"] == 1)
    ].copy()
    patho = patho[patho["outcome"].isin(["ALIVE", "DEAD"])].copy()
    return patho


def classify_tiers(
    patient_level: pd.DataFrame,
    hema_cols: list[str],
    biochem_cols: list[str],
) -> dict:
    """Classify variables into Tier I / Tier II / Excluded based on missingness.

    Returns dict with keys: TIER_I_CONT, TIER_I_CAT, TIER_II_CONT, TIER_II_CAT,
    ALL_ANALYSIS_VARS, EXCLUDED_VARS, miss_fracs.
    """
    candidate_continuous = (
        ["age", "ct_gpc", "time_to_event", "days_since_onset"]
        + [c for c in hema_cols if c in patient_level.columns]
    )
    candidate_categorical = ["gender", "state"]

    all_candidate = [c for c in candidate_continuous + candidate_categorical if c in patient_level.columns]
    miss_fracs = patient_level[all_candidate].isnull().mean()

    # Biochem missingness (for Excluded classification)
    biochem_in_patient = [c for c in biochem_cols if c in patient_level.columns]
    miss_fracs_biochem = (
        patient_level[biochem_in_patient].isnull().mean()
        if biochem_in_patient
        else pd.Series(dtype=float)
    )

    tier_i_cont = [c for c in candidate_continuous if miss_fracs.get(c, 1.0) < TIER_I_THRESHOLD]
    tier_i_cat = [c for c in candidate_categorical if miss_fracs.get(c, 1.0) < TIER_I_THRESHOLD]

    tier_ii_cont = [
        c for c in candidate_continuous
        if TIER_I_THRESHOLD <= miss_fracs.get(c, 1.0) < TIER_II_THRESHOLD
    ]
    tier_ii_cat = [
        c for c in candidate_categorical
        if TIER_I_THRESHOLD <= miss_fracs.get(c, 1.0) < TIER_II_THRESHOLD
    ]

    excluded = [c for c in biochem_in_patient if miss_fracs_biochem.get(c, 1.0) >= TIER_II_THRESHOLD]
    excluded += [c for c in candidate_continuous if miss_fracs.get(c, 1.0) >= TIER_II_THRESHOLD]
    excluded = list(dict.fromkeys(excluded))

    return {
        "TIER_I_CONT": tier_i_cont,
        "TIER_I_CAT": tier_i_cat,
        "TIER_I_VARS": tier_i_cont + tier_i_cat,
        "TIER_II_CONT": tier_ii_cont,
        "TIER_II_CAT": tier_ii_cat,
        "TIER_II_VARS": tier_ii_cont + tier_ii_cat,
        "ALL_ANALYSIS_VARS": tier_i_cont + tier_i_cat + tier_ii_cont + tier_ii_cat,
        "EXCLUDED_VARS": excluded,
        "miss_fracs": miss_fracs,
        "miss_fracs_biochem": miss_fracs_biochem,
    }


def get_analysis_ready() -> dict:
    """Convenience function: runs the full pipeline.

    Returns dict with keys:
        cohort, positive_diagnostic, patient_level, pathogenesis,
        tiers, hema_cols, biochem_cols, symptom_cols
    """
    raw = load_raw_tables()
    cohort, hema_cols, biochem_cols, symptom_cols = build_cohort(raw)

    positive_diagnostic = get_positive_diagnostic_cohort(cohort)
    patient_level = get_patient_level(cohort)
    pathogenesis = get_pathogenesis_cohort(cohort)
    tiers = classify_tiers(patient_level, hema_cols, biochem_cols)

    return {
        "cohort": cohort,
        "positive_diagnostic": positive_diagnostic,
        "patient_level": patient_level,
        "pathogenesis": pathogenesis,
        "tiers": tiers,
        "hema_cols": hema_cols,
        "biochem_cols": biochem_cols,
        "symptom_cols": symptom_cols,
    }
