"""Build publication-ready Chapter 1 figures.

This module supports both notebook-based analysis and batch export of the
final Chapter 1 figures.
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegressionCV
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from analyses.config import (  # type: ignore
        LAB_FIGURE_VARS,
        MISSINGNESS_FIGURE_VARS,
        OUTCOME_ORDER,
        PALETTE_GROUPS,
        PATHOGENESIS_FIGURE_VARS,
        PRIMARY_DIAGNOSTIC_VARS,
    )
    from analyses.data_loader import (  # type: ignore
        get_analysis_ready,
        get_complete_case_subset,
        get_pathogenesis_binned_means,
    )
    from analyses.naming import display_name  # type: ignore
    from analyses.plotting import (  # type: ignore
        add_panel_label,
        finalize_axes,
        outcome_palette,
        save_figure,
        set_integer_ticks,
        set_publication_style,
        wrap_label,
    )
else:
    from .config import (
        LAB_FIGURE_VARS,
        MISSINGNESS_FIGURE_VARS,
        OUTCOME_ORDER,
        PALETTE_GROUPS,
        PATHOGENESIS_FIGURE_VARS,
        PRIMARY_DIAGNOSTIC_VARS,
    )
    from .data_loader import (
        get_analysis_ready,
        get_complete_case_subset,
        get_pathogenesis_binned_means,
    )
    from .naming import display_name
    from .plotting import (
        add_panel_label,
        finalize_axes,
        outcome_palette,
        save_figure,
        set_integer_ticks,
        set_publication_style,
        wrap_label,
    )


def _format_state_name(name: str) -> str:
    return str(name).replace("_", " ").title()


def load_analysis_context() -> dict[str, pd.DataFrame]:
    """Load Chapter 1 analysis tables with the publication plotting style applied."""
    set_publication_style()
    analysis = get_analysis_ready()
    analysis["patient"] = analysis["diagnostic_patient"]
    return analysis


def _prepare_logistic_design(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series, list[str], list[str]]:
    model_df = df[["outcome"] + PRIMARY_DIAGNOSTIC_VARS].dropna().copy()
    model_df["male"] = (model_df["gender_clean"] == "M").astype(int)
    model_df["state"] = model_df["state"].astype(str)
    y = (model_df["outcome"] == "DEAD").astype(int)
    numeric = ["age", "ct_gpc", "male"]
    categorical = ["state"]
    X = model_df[numeric + categorical].copy()
    return X, y, numeric, categorical


def _fit_logistic_model(X: pd.DataFrame, y: pd.Series, numeric: list[str], categorical: list[str]) -> tuple[Pipeline, list[str]]:
    state_categories = [sorted(X["state"].unique())]
    preprocess = ColumnTransformer(
        transformers=[
            ("num", Pipeline([("imputer", SimpleImputer(strategy="median")), ("scale", StandardScaler())]), numeric),
            (
                "cat",
                OneHotEncoder(categories=state_categories, drop="first", handle_unknown="ignore"),
                categorical,
            ),
        ]
    )
    model = LogisticRegressionCV(
        penalty="elasticnet",
        solver="saga",
        l1_ratios=[1.0],
        cv=5,
        scoring="roc_auc",
        max_iter=5000,
        n_jobs=-1,
        class_weight="balanced",
        random_state=42,
        refit=True,
    )
    pipe = Pipeline([("preprocess", preprocess), ("model", model)])
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", category=FutureWarning, module="sklearn.linear_model._logistic")
        pipe.fit(X, y)

    feature_names = list(pipe.named_steps["preprocess"].get_feature_names_out())
    return pipe, feature_names


def _bootstrap_logistic(pipe: Pipeline, X: pd.DataFrame, y: pd.Series, feature_names: list[str], n_boot: int = 40) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    coefs = []
    X_reset = X.reset_index(drop=True)
    y_reset = y.reset_index(drop=True)
    for _ in range(n_boot):
        idx = rng.integers(0, len(X_reset), len(X_reset))
        xb = X_reset.iloc[idx]
        yb = y_reset.iloc[idx]
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", category=FutureWarning, module="sklearn.linear_model._logistic")
            pipe.fit(xb, yb)
        coefs.append(pd.Series(pipe.named_steps["model"].coef_[0], index=feature_names))
    coef_df = pd.DataFrame(coefs)
    return coef_df


def _logistic_summary(df: pd.DataFrame) -> pd.DataFrame:
    X, y, numeric, categorical = _prepare_logistic_design(df)
    pipe, feature_names = _fit_logistic_model(X, y, numeric, categorical)
    boot = _bootstrap_logistic(pipe, X, y, feature_names)
    point = pd.Series(pipe.named_steps["model"].coef_[0], index=feature_names)
    summary = pd.DataFrame(
        {
            "coef": point,
            "lower": boot.quantile(0.025),
            "upper": boot.quantile(0.975),
        }
    )
    summary = summary[summary["coef"].abs() > 1e-6].copy()
    summary["or"] = np.exp(summary["coef"])
    summary["or_lower"] = np.exp(summary["lower"])
    summary["or_upper"] = np.exp(summary["upper"])

    def label_for_feature(name: str) -> str:
        name = name.replace("num__", "").replace("cat__", "")
        if name == "age":
            return "Age (per SD)"
        if name == "ct_gpc":
            return "CT value (per SD)"
        if name == "male":
            return "Male sex"
        if name.startswith("state_"):
            return f"State: {_format_state_name(name.split('state_', 1)[1])}"
        return name

    summary["label"] = [label_for_feature(name) for name in summary.index]
    summary = summary.sort_values("or")
    return summary


def logistic_summary(df: pd.DataFrame) -> pd.DataFrame:
    """Return odds-ratio summaries for the presentation-time logistic model."""
    return _logistic_summary(df).copy()


def make_missingness_barplot(
    patient: pd.DataFrame,
    pathogenesis: pd.DataFrame,
    *,
    save: bool = False,
) -> tuple[Figure, Axes, pd.DataFrame]:
    rows = []
    for var in MISSINGNESS_FIGURE_VARS:
        if var in patient.columns:
            cohort_name = "Diagnostic" if var in PRIMARY_DIAGNOSTIC_VARS or var in ["days_since_onset"] else "Laboratory subset"
            rows.append(
                {
                    "variable": display_name(var),
                    "completeness": 1 - patient[var].isna().mean(),
                    "group": cohort_name,
                }
            )
        if var in pathogenesis.columns and var not in PRIMARY_DIAGNOSTIC_VARS:
            rows.append(
                {
                    "variable": f"{display_name(var)}",
                    "completeness": 1 - pathogenesis[var].isna().mean(),
                    "group": "Pathogenesis",
                }
            )
    plot_df = pd.DataFrame(rows)
    plot_df = plot_df.sort_values(["group", "completeness"], ascending=[True, False]).drop_duplicates(subset=["variable", "group"])

    fig, ax = plt.subplots(figsize=(8.2, 7.8))
    sns.barplot(
        data=plot_df,
        y="variable",
        x="completeness",
        hue="group",
        orient="h",
        dodge=False,
        palette=PALETTE_GROUPS,
        ax=ax,
    )
    ax.set_xlim(0, 1)
    ax.set_xlabel("Completeness proportion")
    ax.set_ylabel("")
    ax.legend(title="Subset", loc="lower right")
    finalize_axes(ax)
    if save:
        save_figure(fig, "fig_missingness_barplot")
    return fig, ax, plot_df


def make_missingness_matrix(
    patient: pd.DataFrame,
    *,
    save: bool = False,
) -> tuple[Figure, Axes, pd.DataFrame]:
    vars_for_matrix = [v for v in MISSINGNESS_FIGURE_VARS if v in patient.columns]
    matrix_df = patient[["outcome"] + vars_for_matrix].copy()
    matrix_df["observed"] = matrix_df[vars_for_matrix].notna().sum(axis=1)
    matrix_df = matrix_df.sort_values(["outcome", "observed"], ascending=[True, False]).head(600)
    matrix = matrix_df[vars_for_matrix].notna().to_numpy(dtype=int)

    fig, ax = plt.subplots(figsize=(10.5, 5.5))
    ax.imshow(matrix, aspect="auto", interpolation="nearest", cmap="Greys")
    ax.set_xticks(range(len(vars_for_matrix)))
    ax.set_xticklabels([wrap_label(display_name(v), 14) for v in vars_for_matrix], rotation=45, ha="right")
    ax.set_yticks([])
    ax.set_xlabel("Variables")
    ax.set_ylabel("Patients")
    finalize_axes(ax)
    if save:
        save_figure(fig, "fig_missing_data_matrix")
    return fig, ax, matrix_df


def make_demographics_figure(
    patient: pd.DataFrame,
    *,
    save: bool = False,
) -> tuple[Figure, np.ndarray, dict[str, pd.DataFrame]]:
    palette = outcome_palette()
    fig, axes = plt.subplots(2, 2, figsize=(10.5, 8.0))
    axes = axes.flatten()

    sns.violinplot(data=patient, x="outcome", y="age", hue="outcome", order=OUTCOME_ORDER, hue_order=OUTCOME_ORDER, palette=palette, cut=0, inner="quartile", legend=False, ax=axes[0])
    axes[0].set_xlabel("")
    axes[0].set_ylabel("Age (years)")
    axes[0].set_title("Age by outcome")
    add_panel_label(axes[0], "A")
    finalize_axes(axes[0])

    ct_df = patient.dropna(subset=["ct_gpc"]).copy()
    sns.boxplot(data=ct_df, x="outcome", y="ct_gpc", hue="outcome", order=OUTCOME_ORDER, hue_order=OUTCOME_ORDER, palette=palette, width=0.55, ax=axes[1], fliersize=1.5, legend=False)
    axes[1].set_xlabel("")
    axes[1].set_ylabel("CT value (GPC)")
    axes[1].set_title("CT value by outcome")
    add_panel_label(axes[1], "B")
    finalize_axes(axes[1])

    annual = patient.dropna(subset=["year"]).groupby("year").size().reset_index(name="n")
    sns.lineplot(data=annual, x="year", y="n", marker="o", color="#365C8D", linewidth=2.0, ax=axes[2])
    axes[2].set_title("Confirmed-positive patients by year")
    axes[2].set_xlabel("Year")
    axes[2].set_ylabel("Patients")
    set_integer_ticks(axes[2], "x")
    add_panel_label(axes[2], "C")
    finalize_axes(axes[2])

    cfr = (
        patient.dropna(subset=["age_group"])
        .groupby("age_group", observed=False)["event"]
        .mean()
        .reset_index()
    )
    sns.barplot(data=cfr, x="age_group", y="event", color="#B35C44", ax=axes[3])
    axes[3].set_title("Case fatality rate by age group")
    axes[3].set_xlabel("Age group")
    axes[3].set_ylabel("Case fatality rate")
    axes[3].set_ylim(0, max(0.4, cfr["event"].max() * 1.15))
    add_panel_label(axes[3], "D")
    finalize_axes(axes[3])

    fig.tight_layout()
    if save:
        save_figure(fig, "fig_demographics")
    return fig, axes, {"annual": annual, "cfr": cfr}


def make_logistic_forest(
    patient: pd.DataFrame,
    *,
    save: bool = False,
    display_terms: list[str] | None = None,
) -> tuple[Figure, Axes, pd.DataFrame] | None:
    summary = _logistic_summary(patient)
    display_order = display_terms or ["CT value (per SD)", "Age (per SD)", "Male sex"]
    summary = summary[summary["label"].isin(display_order)].copy()
    summary["label"] = pd.Categorical(summary["label"], categories=display_order, ordered=True)
    summary = summary.sort_values("label")

    if summary.empty:
        return

    xerr = np.vstack(
        [
            np.clip(summary["or"] - summary["or_lower"], 0, None),
            np.clip(summary["or_upper"] - summary["or"], 0, None),
        ]
    )
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    ax.axvline(1.0, color="#666666", linewidth=1.0, linestyle="--")
    ax.errorbar(
        summary["or"],
        summary["label"],
        xerr=xerr,
        fmt="o",
        color="#365C8D",
        ecolor="#365C8D",
        elinewidth=1.2,
        capsize=3,
    )
    finite_bounds = np.concatenate([summary["or_lower"].to_numpy(), summary["or_upper"].to_numpy()])
    finite_bounds = finite_bounds[np.isfinite(finite_bounds)]
    if finite_bounds.size:
        lower = max(0.2, finite_bounds.min() * 0.85)
        upper = finite_bounds.max() * 1.15
        if upper <= lower:
            upper = lower + 0.5
        ax.set_xlim(lower, upper)
    ax.set_xlabel("Odds ratio")
    ax.set_ylabel("")
    ax.set_title("Adjusted presentation-time associations")
    finalize_axes(ax)
    if save:
        save_figure(fig, "fig_logistic_tier1_forest")
    return fig, ax, summary


def make_availability_heatmap(
    patient: pd.DataFrame,
    *,
    save: bool = False,
) -> tuple[Figure, Axes, pd.DataFrame]:
    variables = [v for v in ["age", "gender_clean", "state", "ct_gpc"] + LAB_FIGURE_VARS + ["il_6", "il_8"] if v in patient.columns]
    heatmap_df = (
        patient.groupby("outcome")[variables]
        .apply(lambda frame: 1 - frame.isna().mean())
        .T
    )
    heatmap_df = heatmap_df.loc[:, [c for c in OUTCOME_ORDER if c in heatmap_df.columns]]
    heatmap_df.index = [display_name(idx) for idx in heatmap_df.index]

    fig, ax = plt.subplots(figsize=(5.8, 6.8))
    sns.heatmap(heatmap_df, annot=True, fmt=".2f", cmap="Blues", vmin=0, vmax=1, cbar_kws={"label": "Completeness"}, ax=ax)
    ax.set_xlabel("Outcome")
    ax.set_ylabel("")
    finalize_axes(ax)
    if save:
        save_figure(fig, "fig_symptom_heatmap")
    return fig, ax, heatmap_df


def make_biomarker_figure(
    patient: pd.DataFrame,
    *,
    save: bool = False,
) -> tuple[Figure, np.ndarray, pd.DataFrame]:
    palette = outcome_palette()
    fig, axes = plt.subplots(2, 3, figsize=(11.0, 7.5))
    axes = axes.flatten()
    subset_sizes = []

    for idx, var in enumerate(LAB_FIGURE_VARS):
        ax = axes[idx]
        subset = get_complete_case_subset(patient[["outcome", var]], [var, "outcome"])
        subset_sizes.append({"variable": display_name(var), "n": len(subset)})
        if subset.empty:
            ax.set_visible(False)
            continue
        sns.boxplot(data=subset, x="outcome", y=var, hue="outcome", order=OUTCOME_ORDER, hue_order=OUTCOME_ORDER, palette=palette, width=0.55, ax=ax, fliersize=1.5, legend=False)
        sns.stripplot(data=subset.sample(min(len(subset), 400), random_state=42), x="outcome", y=var, order=OUTCOME_ORDER, color="#222222", size=1.8, alpha=0.35, jitter=0.18, ax=ax)
        ax.set_title(display_name(var))
        ax.set_xlabel("")
        ax.set_ylabel("")
        if var in {"AST", "ALT", "creatinine", "bun"}:
            ax.set_yscale("log")
        ax.text(0.02, 0.98, f"n={len(subset)}", transform=ax.transAxes, ha="left", va="top", fontsize=8)
        add_panel_label(ax, chr(ord("A") + idx))
        finalize_axes(ax)

    fig.tight_layout()
    if save:
        save_figure(fig, "fig_biomarkers_outcome")
    return fig, axes, pd.DataFrame(subset_sizes)


def _trajectory_panel(ax, pathogenesis: pd.DataFrame, var: str, *, max_day: int = 30) -> None:
    palette = outcome_palette()
    subset = pathogenesis[["idPatients", "outcome", "days_since_onset", var]].dropna().copy()
    subset = subset[subset["days_since_onset"].between(0, max_day, inclusive="both")]
    if subset.empty:
        ax.set_visible(False)
        return

    sample_ids = subset["idPatients"].drop_duplicates().sample(min(subset["idPatients"].nunique(), 70), random_state=42)
    for outcome, color in palette.items():
        patient_subset = subset[(subset["outcome"] == outcome) & (subset["idPatients"].isin(sample_ids))]
        for _, frame in patient_subset.groupby("idPatients"):
            ax.plot(frame["days_since_onset"], frame[var], color=color, alpha=0.08, linewidth=0.7)

    binned = get_pathogenesis_binned_means(pathogenesis, var, max_day=max_day)
    if not binned.empty:
        sns.lineplot(data=binned, x="time_bin", y=var, hue="outcome", hue_order=OUTCOME_ORDER, palette=palette, linewidth=2.6, estimator="mean", errorbar=None, legend=False, ax=ax)

    ax.set_title(display_name(var))
    ax.set_xlabel("Days since symptom onset")
    ax.set_ylabel("")
    if var in {"AST", "ALT", "creatinine", "bun"}:
        ax.set_yscale("log")
    finalize_axes(ax)


def make_pathogenesis_trajectories(
    pathogenesis: pd.DataFrame,
    *,
    save: bool = False,
) -> tuple[Figure, np.ndarray]:
    fig, axes = plt.subplots(2, 3, figsize=(11.0, 7.4), sharex=True)
    axes = axes.flatten()
    for idx, var in enumerate(PATHOGENESIS_FIGURE_VARS):
        _trajectory_panel(axes[idx], pathogenesis, var)
        add_panel_label(axes[idx], chr(ord("A") + idx))

    legend_handles = [
        Line2D([0], [0], color=color, lw=2.6, label=label.title())
        for label, color in outcome_palette().items()
    ]
    fig.legend(handles=legend_handles, loc="upper center", ncol=2, frameon=False)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    if save:
        save_figure(fig, "fig_patho_trajectories")
    return fig, axes


def main() -> None:
    analysis = load_analysis_context()
    patient = analysis["patient"]
    pathogenesis = analysis["pathogenesis"]

    for figure in [
        make_missingness_matrix(patient, save=True),
        make_missingness_barplot(patient, pathogenesis, save=True),
        make_demographics_figure(patient, save=True),
        make_logistic_forest(patient, save=True),
        make_availability_heatmap(patient, save=True),
        make_biomarker_figure(patient, save=True),
        make_pathogenesis_trajectories(pathogenesis, save=True),
    ]:
        if figure is not None:
            plt.close(figure[0])


if __name__ == "__main__":
    main()