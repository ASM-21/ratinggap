"""Track 2 experiment: insulation aging per unit of peak, by season and peak duration.

Controlled design, no load data needed: the same transformer, a 0.5 pu base load, and one
daily peak block of height P (per unit of nameplate) lasting D hours from 17:00 local, run
against the hottest and coldest week's mean diurnal ambient from TMY3 files. Each design
day repeats for 5 days and the last day is scored, so the oil starts warm.

Questions:
  1. At equal percent-of-nameplate peak, how much faster does a hot week age insulation
     than a cold week?
  2. How high can a winter peak go before it ages as much as a summer peak of 120%?
  3. How much of the cold-weather advantage does a long (heat-pump-like) peak give back?
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import transformer as tx
from . import weather

STEP_MIN = 5.0
BASE_PU = 0.5
START_HOUR = 17
SPINUP_DAYS = 5


def design_day(site_id: str, kind: str) -> np.ndarray:
    """Mean hourly ambient (local standard time) over the hottest or coldest 7-day window."""
    site = {s.site_id: s for s in weather.load_manifest(which=None)}[site_id]
    meta, df = weather.load_site(site)
    days = df.ambient_c.to_numpy().reshape(365, 24)  # EPW rows: local standard time, hour 1 = 00:00-01:00, Jan 1 onward
    weekly = pd.Series(days.mean(axis=1)).rolling(7).mean().to_numpy()
    end = int(np.nanargmax(weekly) if kind == "hot" else np.nanargmin(weekly)) + 1
    return days[end - 7:end].mean(axis=0)  # whole local days, so hour-of-day stays aligned


def day_profile(peak_pu: float, hours: float) -> np.ndarray:
    steps = int(24 * 60 / STEP_MIN)
    clock = np.arange(steps) * STEP_MIN / 60.0
    in_peak = ((clock - START_HOUR) % 24) < hours
    return np.where(in_peak, peak_pu, BASE_PU)


def run_day(spec: tx.TransformerSpec, ambient_hourly: np.ndarray, peak_pu: float, hours: float) -> dict:
    load = np.tile(day_profile(peak_pu, hours), SPINUP_DAYS)
    amb = np.tile(np.repeat(ambient_hourly, int(60 / STEP_MIN)), SPINUP_DAYS)
    res = tx.simulate(spec, load, amb, STEP_MIN)
    last = res.iloc[-int(24 * 60 / STEP_MIN):]
    return {"equivalent_aging": tx.equivalent_aging(last), "max_hot_spot_c": float(last.hot_spot_c.max())}


def winter_equal_aging_peak(spec, winter_amb, summer_amb, summer_peak=1.2, hours=2.0) -> float:
    """Peak (pu) a winter day can carry for `hours` and age exactly as much as the summer day."""
    target = run_day(spec, summer_amb, summer_peak, hours)["equivalent_aging"]
    lo, hi = 0.5, 4.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if run_day(spec, winter_amb, mid, hours)["equivalent_aging"] < target:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)
