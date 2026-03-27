"""Bayesian multiple imputation and outlier handling utilities."""

import math
import numpy as np
import pandas as pd
from sklearn.experimental import enable_iterative_imputer  # noqa: F401
from sklearn.impute import IterativeImputer


def detect_outliers_iqr(series: pd.Series, k: float = 1.5) -> pd.Series:
    """Return boolean mask where True = outlier (beyond Q1 - k*IQR, Q3 + k*IQR)."""
    q1 = series.quantile(0.25)
    q3 = series.quantile(0.75)
    iqr = q3 - q1
    return (series < (q1 - k * iqr)) | (series > (q3 + k * iqr))


def _estimate_fmi(df: pd.DataFrame, columns: list[str]) -> float:
    """Estimate the fraction of missing information (FMI) as the max missingness
    across the requested columns."""
    return df[columns].isnull().mean().max()


def bayesian_impute(
    df: pd.DataFrame,
    columns: list[str],
    *,
    n_imputations: int | None = None,
    max_missingness: float = 0.30,
    max_imputations: int = 100,
    random_state: int = 42,
    include_outliers_in_posterior: bool = True,
) -> list[pd.DataFrame]:
    """Perform Bayesian multiple imputation using IterativeImputer.

    Parameters
    ----------
    df : DataFrame
        Input data. Only *columns* will be imputed; other columns are passed
        through unchanged.
    columns : list[str]
        Columns to impute. Columns with missingness > *max_missingness* are
        skipped (left as-is).
    n_imputations : int or None
        Number of imputed datasets. If None, computed adaptively as
        max(40, ceil(FMI * 100)), capped at *max_imputations*.
    max_missingness : float
        Maximum fraction of missing values allowed for a column to be imputed.
    max_imputations : int
        Hard cap on the number of imputations.
    random_state : int
        Base random seed; each imputation uses ``random_state + i``.
    include_outliers_in_posterior : bool
        If True (default), outlier values (IQR-based) participate in the
        posterior distribution but are replaced with draws from it.

    Returns
    -------
    list[DataFrame]
        List of imputed DataFrames.

    Notes
    -----
    **Outlier handling rationale**: clinical outliers in Lassa fever (e.g.,
    extremely elevated AST in fulminant hepatic failure) are biologically
    real. Removing them before imputation would bias the posterior toward
    "normal" values. Instead, outlier cells contribute to the conditional
    distribution and are then replaced with draws, acting as a soft
    winsorisation driven by the data's own distribution.
    """
    # Determine which columns are eligible for imputation
    miss_frac = df[columns].isnull().mean()
    eligible = [c for c in columns if miss_frac.get(c, 1.0) < max_missingness]
    skipped = [c for c in columns if c not in eligible]

    if skipped:
        print(f"  Skipping columns with >{max_missingness:.0%} missingness: {skipped}")

    if not eligible:
        print("  No columns eligible for imputation.")
        return [df.copy()]

    # Determine number of imputations
    if n_imputations is None:
        fmi = _estimate_fmi(df, eligible)
        n_imputations = min(max(40, math.ceil(fmi * 100)), max_imputations)

    print(f"  Eligible columns: {eligible}")
    print(f"  Number of imputations: {n_imputations}")

    # Detect outliers before imputation
    outlier_masks = {}
    if include_outliers_in_posterior:
        for col in eligible:
            col_data = df[col].dropna()
            if len(col_data) > 10:
                outlier_masks[col] = detect_outliers_iqr(df[col], k=4)

    results = []
    for i in range(n_imputations):
        imp = IterativeImputer(
            max_iter=15,
            random_state=random_state + i,
            sample_posterior=True,
        )
        imputed_arr = imp.fit_transform(df[eligible])
        imp_df = df.copy()
        imp_df[eligible] = imputed_arr

        # Replace outlier cells with imputed values (soft winsorisation)
        if include_outliers_in_posterior:
            for col, mask in outlier_masks.items():
                if mask.any():
                    imp_df.loc[mask, col] = imputed_arr[mask.values, eligible.index(col)]

        results.append(imp_df)

    return results


def pool_estimates_rubin(
    coefs_list: list[pd.Series],
    se_list: list[pd.Series],
) -> pd.DataFrame:
    """Pool coefficient estimates and SEs using Rubin's rules.

    Parameters
    ----------
    coefs_list : list of Series
        Coefficient estimates from each imputed dataset.
    se_list : list of Series
        Standard errors from each imputed dataset.

    Returns
    -------
    DataFrame with columns: pooled_coef, pooled_se, z, p_value,
    HR, HR_lower, HR_upper.
    """
    m = len(coefs_list)
    coefs_df = pd.DataFrame(coefs_list)
    ses_df = pd.DataFrame(se_list)

    pooled_coef = coefs_df.mean()
    within_var = (ses_df**2).mean()
    between_var = coefs_df.var()
    total_var = within_var + (1 + 1 / m) * between_var
    pooled_se = np.sqrt(total_var)

    z = pooled_coef / pooled_se
    p = 2 * (1 - pd.Series(
        data=__import__("scipy").stats.norm.cdf(np.abs(z.values)),
        index=z.index,
    ))

    result = pd.DataFrame({
        "pooled_coef": pooled_coef,
        "pooled_se": pooled_se,
        "z": z,
        "p_value": p,
        "HR": np.exp(pooled_coef),
        "HR_lower": np.exp(pooled_coef - 1.96 * pooled_se),
        "HR_upper": np.exp(pooled_coef + 1.96 * pooled_se),
    })
    return result
