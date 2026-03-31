"""Publication-ready figure utilities for Chapter 1."""

import textwrap
import numpy as np
import pandas as pd
from pathlib import Path
import matplotlib as mpl
import matplotlib.pyplot as plt
import seaborn as sns
from matplotlib.ticker import MaxNLocator

from .config import IMAGE_DIR, FIGURE_FORMATS, PALETTE_OUTCOME, SNS_RC, SAVE_DPI
from .naming import DISPLAY_NAMES


def set_publication_style() -> None:
    """Apply a consistent publication-ready plotting theme."""
    sns.set_theme(style="white", context="paper")
    mpl.rcParams.update(SNS_RC)
    mpl.rcParams.update(
        {
            "savefig.bbox": "tight",
            "savefig.facecolor": "white",
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "axes.edgecolor": "#333333",
            "axes.linewidth": 0.8,
            "grid.color": "#E5E5E5",
            "grid.linewidth": 0.6,
        }
    )


def save_figure(fig, name: str, formats: tuple[str, ...] = FIGURE_FORMATS) -> None:
    """Save *fig* to IMAGE_DIR in the requested formats."""
    IMAGE_DIR.mkdir(exist_ok=True)
    fig.set_dpi(SAVE_DPI)
    for fmt in formats:
        fig.savefig(IMAGE_DIR / f"{name}.{fmt}", bbox_inches="tight", facecolor="white")


def finalize_axes(ax, *, xlabel: str | None = None, ylabel: str | None = None) -> None:
    """Apply consistent final formatting to a single axes."""
    if xlabel is not None:
        ax.set_xlabel(xlabel)
    if ylabel is not None:
        ax.set_ylabel(ylabel)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.tick_params(labelsize=9)


def add_panel_label(ax, label: str) -> None:
    """Add a bold panel label in axes coordinates."""
    ax.text(
        -0.12,
        1.05,
        label,
        transform=ax.transAxes,
        fontsize=13,
        fontweight="bold",
        va="bottom",
        ha="left",
    )


def wrap_label(text: str, width: int = 24) -> str:
    """Wrap a long label across multiple lines."""
    return "\n".join(textwrap.wrap(str(text), width=width))


def outcome_palette() -> dict[str, str]:
    """Return the canonical outcome palette."""
    return PALETTE_OUTCOME.copy()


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


def set_integer_ticks(ax, axis: str = "x") -> None:
    """Force integer ticks when counts or day bins are plotted."""
    locator = MaxNLocator(integer=True)
    if axis == "x":
        ax.xaxis.set_major_locator(locator)
    else:
        ax.yaxis.set_major_locator(locator)

