"""Track 5: thermal inertia. Does steady state overstate or understate the error?

Hourly analysis treats each hour as if the conductor reached its steady-state
temperature. A real conductor lags the weather with a time constant of minutes,
so a calm spell shorter than that is partly ridden through. This track
integrates the IEEE 738 non-steady heat balance

    m C_p dT_c/dt = I^2 R(T_c) + q_s - q_c - q_r

through the whole year with weather interpolated linearly between hours, and
asks how much of the steady-state exceedance survives.
"""
from __future__ import annotations

import numpy as np

from .heat_balance import Conductor, convective_loss, radiative_loss


def step(cond: Conductor, t_c, current, t_a, wind, angle, q_s, dt_s, elev=0.0):
    q_in = current**2 * cond.resistance(t_c) + q_s
    q_out = convective_loss(cond, t_c, t_a, wind, angle, elev) + radiative_loss(cond, t_c, t_a)
    return t_c + dt_s * (q_in - q_out) / cond.heat_capacity


def time_constant(cond: Conductor, i_from, i_to, t_a, wind, angle, q_s, t0, dt_s=1.0,
                  max_s=4 * 3600, elev=0.0):
    """Seconds to cover 63.2% of a step change in current from steady state t0."""
    from .heat_balance import conductor_temperature

    t_end = float(conductor_temperature(cond, i_to, t_a, wind, angle, q_s, elev))
    target = t0 + 0.632 * (t_end - t0)
    t = t0
    for k in range(int(max_s / dt_s)):
        t = float(step(cond, t, i_to, t_a, wind, angle, q_s, dt_s, elev))
        if (t_end > t0 and t >= target) or (t_end < t0 and t <= target):
            return (k + 1) * dt_s, t_end
    return float("nan"), t_end


def simulate_year(cond: Conductor, current, t_a, wind, angle, q_s, dt_s=60.0, elev=0.0,
                  t_init=None):
    """Integrate conductor temperature through hourly series (columns = scenarios).

    Inputs are arrays of shape (hours, k). Weather and current are interpolated
    linearly within each hour (angle is held). Returns (hourly maximum, value at
    the top of each hour), both shape (hours, k).
    """
    current, t_a, wind, angle, q_s = (np.atleast_2d(np.asarray(x, dtype=float).T).T
                                      for x in (current, t_a, wind, angle, q_s))
    n = current.shape[0]
    sub = int(round(3600.0 / dt_s))
    t_c = (t_a[0] + 20.0) if t_init is None else np.asarray(t_init, dtype=float)
    out = np.empty_like(current)
    mark = np.empty_like(current)
    for h in range(n):
        mark[h] = t_c
        h2 = min(h + 1, n - 1)
        tmax = np.full(current.shape[1], -np.inf)
        for s in range(sub):
            f = s / sub
            lerp = lambda x: (1 - f) * x[h] + f * x[h2]  # noqa: E731
            t_c = step(cond, t_c, lerp(current), lerp(t_a), lerp(wind), angle[h], lerp(q_s),
                       dt_s, elev)
            tmax = np.maximum(tmax, t_c)
        out[h] = tmax
    return out, mark
