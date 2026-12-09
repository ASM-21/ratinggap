"""Track 3 slice: two-way error of a static line rating against hourly weather.

For each site, line azimuth, surface condition and calm treatment, compute the hourly
IEEE 738 rating with that hour's ambient, wind and measured solar, and compare it with
the static rating computed by the same model at the static assumptions.

Attribution: the log ratio ln(I_hourly / I_static) is split exactly into wind (speed and
angle together), ambient and solar contributions with a three-player Shapley
decomposition over the 2^3 combinations of "this factor at its hourly value, the
others at their static values". Contributions sum to the total by construction.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations

import numpy as np
import pandas as pd

from . import physics
from .assets import ConductorSpec
from .weather import ASOS_CALM_THRESHOLD_MS

FACTORS = ("wind", "ambient", "solar")
AZIMUTHS_DEG = (0.0, 45.0, 90.0, 135.0)  # line orientations, east of north; 180 deg symmetric
CALM_LOW_MS = 0.0
CALM_HIGH_MS = ASOS_CALM_THRESHOLD_MS


@dataclass(frozen=True)
class Case:
    conductor: ConductorSpec
    eps: float
    alpha: float
    tmax_c: float
    calm_ms: float  # value substituted for reported-calm hours
    unknown_dir: str = "perpendicular"  # angle used for non-calm hours with no reported direction


def _hourly_inputs(df: pd.DataFrame, span, calm_ms: float, unknown_dir: str = "perpendicular"):
    """Hourly wind with reported calms replaced by calm_ms.

    A calm hour has no meaningful direction. At calm_ms = 0 direction is irrelevant
    (IEEE 738 takes the natural-convection maximum). At the upper bracket the wind is
    placed perpendicular to the line, the most favourable angle, so the bracket is a
    true upper bound on the rating.
    """
    wind = df.wind_ms.to_numpy(float).copy()
    wdir = np.radians(df.wind_dir_deg.to_numpy(float))
    calm = df.calm.to_numpy(bool)
    perpendicular = span.conductor_azimuth + np.pi / 2
    wind[calm] = calm_ms
    wdir = np.where(calm, perpendicular, wdir)
    if "dir_unknown" in df:
        unknown = df.dir_unknown.to_numpy(bool)
        fill = perpendicular if unknown_dir == "perpendicular" else span.conductor_azimuth
        wdir = np.where(unknown, fill, wdir)
    return wind, wdir


def evaluate(meta: dict, df: pd.DataFrame, case: Case, azimuth_deg: float) -> pd.DataFrame:
    span = physics.make_span(case.conductor, case.eps, case.alpha, meta["latitude"],
                             meta["longitude"], meta["elevation_m"], azimuth_deg)
    static = physics.static_ampacity(span, case.tmax_c)
    time = df.time_utc.to_numpy()
    wind_h, wdir_h = _hourly_inputs(df, span, case.calm_ms, case.unknown_dir)
    perp = np.full(len(df), span.conductor_azimuth + np.pi / 2)

    def rating(subset: frozenset) -> np.ndarray:
        ws = wind_h if "wind" in subset else np.full(len(df), physics.STATIC_WIND_MS)
        wd = wdir_h if "wind" in subset else perp
        ta = df.ambient_c.to_numpy(float) if "ambient" in subset else np.full(len(df), physics.STATIC_AMBIENT_C)
        if "solar" in subset:
            return physics.ampacity(span, time, ta, ws, wd, case.tmax_c, ghi_wm2=df.ghi_wm2.to_numpy(float))
        return physics.ampacity(span, time, ta, ws, wd, case.tmax_c,
                                fixed_intensity_wm2=physics.STATIC_SOLAR_WM2)

    v = {}
    for r in range(len(FACTORS) + 1):
        for s in combinations(FACTORS, r):
            key = frozenset(s)
            v[key] = np.zeros(len(df)) if not s else np.log(rating(key) / static)

    n = len(FACTORS)
    weight = {0: 1 / 3, 1: 1 / 6, 2: 1 / 3}  # |S|! (n-|S|-1)! / n! for n = 3
    phi = {}
    for f in FACTORS:
        others = [g for g in FACTORS if g != f]
        acc = np.zeros(len(df))
        for r in range(n):
            for s in combinations(others, r):
                key = frozenset(s)
                acc += weight[r] * (v[key | {f}] - v[key])
        phi[f] = acc

    full = v[frozenset(FACTORS)]
    sun_up = physics.sin_solar_altitude(meta["latitude"], meta["longitude"], time) > physics.SUN_UP_SIN_ALT
    out = pd.DataFrame({
        "azimuth_deg": azimuth_deg,
        "static_a": static,
        "hourly_a": static * np.exp(full),
        "log_ratio": full,
        "phi_wind": phi["wind"],
        "phi_ambient": phi["ambient"],
        "phi_solar": phi["solar"],
        "calm": df.calm.to_numpy(bool),
        "sun_up": sun_up,
    })
    return out


def summarize(lines: pd.DataFrame) -> dict:
    """Pool line-hours across azimuths into the per-site metrics."""
    ratio = np.exp(lines.log_ratio)
    unsafe = lines.log_ratio < 0
    total = lines.log_ratio
    var = float(np.var(total))
    var_share = {f: float(np.cov(lines[f"phi_{f}"], total, bias=True)[0, 1] / var) for f in FACTORS}
    under = lines[unsafe]
    return {
        "static_a_mean": float(lines.static_a.mean()),
        "unsafe_share": float(unsafe.mean()),
        "median_headroom_safe": float(np.median(ratio[~unsafe] - 1)) if (~unsafe).any() else float("nan"),
        "mean_deficit_unsafe": float(np.mean(1 - ratio[unsafe])) if unsafe.any() else 0.0,
        "p01_ratio": float(np.quantile(ratio, 0.01)),
        "night_share_of_unsafe": float((~under.sun_up).mean()) if len(under) else float("nan"),
        "calm_share_of_unsafe": float(under.calm.mean()) if len(under) else float("nan"),
        "mean_phi_wind_unsafe": float(under.phi_wind.mean()) if len(under) else float("nan"),
        "mean_phi_ambient_unsafe": float(under.phi_ambient.mean()) if len(under) else float("nan"),
        "mean_phi_solar_unsafe": float(under.phi_solar.mean()) if len(under) else float("nan"),
        "var_share_wind": var_share["wind"],
        "var_share_ambient": var_share["ambient"],
        "var_share_solar": var_share["solar"],
    }
