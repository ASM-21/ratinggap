"""Temperature-driven hourly load shapes for the consequence layer.

A line carries current in proportion to the load it serves, and load rises with heat.
That coincidence decides whether an unsafe hour is ever an overloaded hour. The shape is
fitted on real hourly in-region generation (a load proxy) and regional temperature for
2020-2021 (CarbonCast, Apache-2.0) and then driven by each weather file's own temperature:

    load = sum(hour x daytype dummies) + b1 CDD(T) + b2 HDD(T) + b3 CDD(T24) + b4 HDD(T24)

with CDD/HDD about 18 deg C and T24 the trailing 24-hour mean. The fitted load is divided by
its maximum within each weather year, so the line's demand peaks at exactly the chosen
multiple of its rating once a year. Weather-file temperature stands in for regional mean
temperature, which shifts levels but keeps the timing of peaks.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

DATA = Path(__file__).resolve().parents[2] / "data" / "carboncast" / "load_temp_2020_2021.csv.gz"
TZ = {"ERCO": -6, "FPL": -5, "CISO": -8}  # local standard time offsets
BALANCE_C = 18.0
GLITCH_FRACTION = 0.4  # hours below 40% of median generation are data glitches, dropped


@dataclass(frozen=True)
class LoadModel:
    ba: str
    coef: np.ndarray
    r2: float
    n: int


def _design(time_utc: np.ndarray, temp_c: np.ndarray, tz: int) -> np.ndarray:
    local = pd.to_datetime(time_utc) + pd.to_timedelta(tz, unit="h")
    hour = np.asarray(local.hour)
    weekend = np.asarray(local.day_of_week >= 5).astype(int)
    cell = hour + 24 * weekend
    X = np.zeros((len(cell), 48 + 4))
    X[np.arange(len(cell)), cell] = 1.0
    t = np.asarray(temp_c, dtype=float)
    t24 = pd.Series(t).rolling(24, min_periods=1).mean().to_numpy()
    X[:, 48] = np.maximum(t - BALANCE_C, 0)
    X[:, 49] = np.maximum(BALANCE_C - t, 0)
    X[:, 50] = np.maximum(t24 - BALANCE_C, 0)
    X[:, 51] = np.maximum(BALANCE_C - t24, 0)
    return X


def fit(ba: str) -> LoadModel:
    d = pd.read_csv(DATA, parse_dates=["time_utc"])
    d = d[d.ba == ba].sort_values("time_utc")
    X = _design(d.time_utc.to_numpy(), d.temp_c.to_numpy(), TZ[ba])
    y = d.gen_mw.to_numpy(float)
    ok = y >= GLITCH_FRACTION * np.median(y)
    coef, *_ = np.linalg.lstsq(X[ok], y[ok], rcond=None)
    pred = X[ok] @ coef
    r2 = 1 - np.sum((y[ok] - pred) ** 2) / np.sum((y[ok] - y[ok].mean()) ** 2)
    return LoadModel(ba, coef, float(r2), int(ok.sum()))


def load_fraction(model: LoadModel, time_utc: np.ndarray, temp_c: np.ndarray) -> np.ndarray:
    """Predicted load divided by its maximum over the supplied period (peak = 1)."""
    pred = _design(time_utc, temp_c, TZ[model.ba]) @ model.coef
    return pred / pred.max()
