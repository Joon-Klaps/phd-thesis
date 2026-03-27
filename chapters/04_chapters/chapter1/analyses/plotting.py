"""Shared figure utilities for all analysis notebooks."""

import numpy as np
import pandas as pd
from pathlib import Path

from .config import IMAGE_DIR


def save_figure(fig, name: str, formats: tuple[str, ...] = ("png", "pdf")) -> None:
    """Save *fig* to IMAGE_DIR in the requested formats."""
    IMAGE_DIR.mkdir(exist_ok=True)
    for fmt in formats:
        fig.savefig(IMAGE_DIR / f"{name}.{fmt}", bbox_inches="tight")


def stars(p: float) -> str:
    """Return significance annotation string for a p-value."""
    if p < 0.001:
        return "***"
    if p < 0.01:
        return "**"
    if p < 0.05:
        return "*"
    return "ns"


def iqr_ylim(a: pd.Series, b: pd.Series, k: float = 1.2) -> tuple[float, float]:
    """Compute IQR-based y-axis limits for boxplots.

    Returns a (ymin, ymax) tuple that clips extreme outliers for cleaner
    visualization while keeping the bulk of the data visible.
    """
    c = pd.concat([a, b]).dropna()
    if c.empty:
        return (0, 1)
    q1, q3 = c.quantile([0.25, 0.9])
    iqr = q3 - q1
    margin = iqr * k * 0.05
    lo = max(0, q1 - k * iqr - margin)
    hi = min(q3 + k * iqr + margin, c.max())
    return (lo, hi)
