"""Conductor thermal inertia over hourly weather (IEEE 738 style heat balance, forward Euler).

Within each hour the weather and current are held at that hour's values, exactly as the
steady-state consequence layer does; the only change is that the conductor temperature now
has to travel toward its steady state with heat capacity m c(T):

    m c(T) dT/dt = P_joule(T, I) + P_solar - P_convection(T) - P_radiation(T)

using linerate's own heat-balance terms for that hour. A block of hours starts one hour
before the first exceedance at that hour's steady-state temperature and runs until two hours
after the last, so heat carried over from a hot hour is kept. Several current series (columns)
run together through the same weather.
"""

from __future__ import annotations

import numpy as np

from . import physics
from .assets import HeatCapacity

DT_S = 60.0
STEPS_PER_HOUR = int(3600 / DT_S)


def blocks(exceed: np.ndarray, pad_before: int = 1, pad_after: int = 2) -> list[tuple[int, int]]:
    """Index ranges [start, stop) covering every exceedance run with padding; overlapping ranges merge."""
    out: list[list[int]] = []
    for i in np.flatnonzero(exceed):
        a, b = max(i - pad_before, 0), min(i + pad_after + 1, len(exceed))
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def simulate_block(span, time, ambient, wind, wdir, ghi, current, t0_c, hc: HeatCapacity, hc_scale, tmax_c: float) -> dict:
    """March k columns through hours [0, n). current is (n, k); t0_c and hc_scale are (k,).

    Returns per-column arrays: minutes above tmax, degree-hours above tmax, peak temperature,
    and the number of hours in which the conductor touched tmax at any step.
    """
    current = np.asarray(current, float)
    n, k = current.shape
    t = np.asarray(t0_c, float).copy()
    scale = np.asarray(hc_scale, float)
    minutes = np.zeros(k)
    dh = np.zeros(k)
    peak = t.copy()
    touched = np.zeros(k, int)
    for i in range(n):
        m = physics.thermal_model(span, time[i:i + 1], ambient[i:i + 1], wind[i:i + 1], wdir[i:i + 1], ghi_wm2=ghi[i:i + 1])
        amb = float(ambient[i])
        hour_over = np.zeros(k, bool)
        for _ in range(STEPS_PER_HOUR):
            q = np.asarray(m.compute_heat_balance(t, current[i]), float)
            t = np.maximum(t + DT_S * q / (scale * hc.per_metre(t)), amb)
            over = t > tmax_c
            minutes += over * DT_S / 60.0
            dh += np.where(over, t - tmax_c, 0.0) * DT_S / 3600.0
            hour_over |= over
            peak = np.maximum(peak, t)
        touched += hour_over
    return {"minutes_over": minutes, "degree_hours": dh, "peak_c": peak, "hours_touching": touched}
