"""Statistics on the per-cell table (columns: cell_id, row, col, LST, NDVI, NDBI)."""
from __future__ import annotations

import numpy as np
import pandas as pd

INDICATORS = ["LST", "NDVI", "NDBI"]


def clean(df: pd.DataFrame) -> pd.DataFrame:
    """Drop cells without valid values (e.g. water, clouds) and reset the index."""
    return df.dropna(subset=INDICATORS).reset_index(drop=True)


def add_zscore(df: pd.DataFrame, col: str = "LST") -> pd.DataFrame:
    out = df.copy()
    std = out[col].std(ddof=0)
    out[f"{col}_z"] = 0.0 if std == 0 else (out[col] - out[col].mean()) / std
    return out


def gi_star(df: pd.DataFrame, col: str = "LST") -> pd.DataFrame:
    """Getis-Ord Gi* with queen-contiguity (3x3 window incl. the cell itself) on the grid.

    Adds `gi_z` and `hotspot` (Hot spot / Cold spot at ~95 % and 99 %, else Not significant).
    """
    out = df.copy().reset_index(drop=True)
    n = len(out)
    x = out[col].to_numpy(dtype=float)
    xbar = x.mean()
    s = np.sqrt((x**2).mean() - xbar**2)

    index = {(r, c): i for i, (r, c) in enumerate(zip(out["row"], out["col"]))}
    sum_wx = np.zeros(n)
    w_sum = np.zeros(n)
    for i, (r, c) in enumerate(zip(out["row"], out["col"])):
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                j = index.get((r + dr, c + dc))
                if j is not None:
                    sum_wx[i] += x[j]
                    w_sum[i] += 1.0

    denom = s * np.sqrt((n * w_sum - w_sum**2) / (n - 1)) if n > 1 else np.zeros(n)
    with np.errstate(divide="ignore", invalid="ignore"):
        z = np.where(denom > 0, (sum_wx - xbar * w_sum) / denom, 0.0)
    out["gi_z"] = z
    out["hotspot"] = pd.cut(
        out["gi_z"],
        bins=[-np.inf, -2.58, -1.96, 1.96, 2.58, np.inf],
        labels=["Cold spot 99%", "Cold spot 95%", "Not significant", "Hot spot 95%", "Hot spot 99%"],
    ).astype(str)
    return out


def correlations(df: pd.DataFrame) -> pd.DataFrame:
    """Pearson correlation matrix of the indicators."""
    return df[INDICATORS].corr(method="pearson")


def linear_fit(x: pd.Series, y: pd.Series) -> dict:
    """Least-squares line y = a*x + b with R^2 (numpy only)."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    a, b = np.polyfit(x, y, 1)
    pred = a * x + b
    ss_res = float(((y - pred) ** 2).sum())
    ss_tot = float(((y - y.mean()) ** 2).sum())
    r2 = 0.0 if ss_tot == 0 else 1 - ss_res / ss_tot
    return {"slope": float(a), "intercept": float(b), "r2": r2}


def builtup_vs_green(df: pd.DataFrame, q: float = 0.25) -> dict:
    """Mean LST of the most built-up cells (top-q NDBI) minus the greenest cells (top-q NDVI)."""
    built = df[df["NDBI"] >= df["NDBI"].quantile(1 - q)]
    green = df[df["NDVI"] >= df["NDVI"].quantile(1 - q)]
    return {
        "built_up_mean_lst": float(built["LST"].mean()),
        "green_mean_lst": float(green["LST"].mean()),
        "delta_t": float(built["LST"].mean() - green["LST"].mean()),
    }


def summary(df: pd.DataFrame) -> pd.DataFrame:
    """describe() of the indicators, rounded for display."""
    return df[INDICATORS].describe().T[["count", "mean", "std", "min", "50%", "max"]].round(3)


def hottest(df: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    return df.sort_values("LST", ascending=False).head(n).reset_index(drop=True)
