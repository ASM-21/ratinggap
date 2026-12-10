"""Out-of-sample screen: can a weather-file statistic predict where static ratings fail?

A screen is a one-parameter rule, unsafe_share ~ b * x(w0, T0), where x is the share of hours
with reported wind <= w0 m/s and ambient >= T0 deg C. It needs only a weather file, no thermal
model. The threshold pair and slope are chosen on the seven typical-year sites only, by
leave-one-out error, and then frozen and scored on station-years the fit never saw.

The point is falsifiable: if the thesis (wind carries the error) is right, a wind-and-heat count
should rank unseen stations. If the rule only works on the files it was tuned on, it fails here.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

W0_GRID = (0.0, 0.5, 1.0, 1.5, 2.0)
T0_GRID = (15.0, 20.0, 25.0, 30.0, 35.0)


def feature(df: pd.DataFrame, w0: float, t0: float) -> float:
    return float(((df.wind_ms.to_numpy(float) <= w0 + 1e-9) & (df.ambient_c.to_numpy(float) >= t0)).mean())


def feature_table(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    rows = [{"key": k, "w0": w, "t0": t, "x": feature(df, w, t)}
            for k, df in frames.items() for w in W0_GRID for t in T0_GRID]
    return pd.DataFrame(rows)


def _slope(x: np.ndarray, y: np.ndarray) -> float:
    sxx = float((x * x).sum())
    return float((x * y).sum() / sxx) if sxx > 0 else 0.0


@dataclass(frozen=True)
class Screen:
    w0: float
    t0: float
    slope: float
    loo_mae: float


def fit(features: pd.DataFrame, target: pd.Series) -> Screen:
    """Pick (w0, T0) by leave-one-out mean absolute error on the training keys, then refit the slope on all."""
    best = None
    for (w, t), g in features.groupby(["w0", "t0"]):
        g = g.set_index("key").loc[target.index]
        x, y = g.x.to_numpy(), target.to_numpy(float)
        errs = []
        for i in range(len(x)):
            keep = np.arange(len(x)) != i
            errs.append(abs(_slope(x[keep], y[keep]) * x[i] - y[i]))
        mae = float(np.mean(errs))
        if best is None or mae < best[0] - 1e-12:
            best = (mae, w, t, _slope(x, y))
    mae, w, t, b = best
    return Screen(w0=w, t0=t, slope=b, loo_mae=mae)


def predict(screen: Screen, features: pd.DataFrame) -> pd.Series:
    g = features[(features.w0 == screen.w0) & (features.t0 == screen.t0)].set_index("key").x
    return screen.slope * g


def spearman(a, b) -> float:
    ra = pd.Series(np.asarray(a, float)).rank().to_numpy()
    rb = pd.Series(np.asarray(b, float)).rank().to_numpy()
    return float(np.corrcoef(ra, rb)[0, 1])


def permutation_p(p, y, n_perm: int = 20000, seed: int = 20261210) -> float:
    """One-sided permutation p-value for a Spearman correlation at least as large as observed."""
    rng = np.random.default_rng(seed)
    obs = spearman(p, y)
    rp = pd.Series(np.asarray(p, float)).rank().to_numpy()
    ry = pd.Series(np.asarray(y, float)).rank().to_numpy()
    hits = sum(np.corrcoef(rp, rng.permutation(ry))[0, 1] >= obs - 1e-12 for _ in range(n_perm))
    return (hits + 1) / (n_perm + 1)


def haversine_km(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = np.radians(lat1), np.radians(lat2)
    a = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lon2 - lon1) / 2) ** 2
    return float(2 * 6371.0 * np.arcsin(np.sqrt(a)))


def score(pred: pd.Series, truth: pd.Series, with_p: bool = False) -> dict:
    p, y = pred.loc[truth.index].to_numpy(float), truth.to_numpy(float)
    top = max(1, len(y) // 4)
    hit = len(set(np.argsort(-p)[:top]) & set(np.argsort(-y)[:top])) / top
    out = {"n": int(len(y)), "spearman": round(spearman(p, y), 3), "mae": round(float(np.abs(p - y).mean()), 4),
           "max_abs_err": round(float(np.abs(p - y).max()), 4), "top_quartile_hit_rate": round(hit, 3),
           "median_pred_over_truth": round(float(np.median(p / np.where(y > 0, y, np.nan))), 2)}
    if with_p:
        out["permutation_p_one_sided"] = round(permutation_p(p, y), 5)
    return out
