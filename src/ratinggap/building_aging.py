"""Track 2c: transformer aging under measured building loads (Building Data Genome 2).

Each building-year is treated as if one transformer served it alone, sized so the year's hourly
peak is p times nameplate. The Clause 7 model (src/ratinggap/transformer.py) is marched over
the year for every building at once, and p_star, the peak at which yearly insulation aging
equals normal life, is found by bisection for all buildings together.

The vectorized march keeps no full time-series state: it carries the top-oil and hot-spot
rises as vectors over buildings and accumulates the aging factor, so a thousand building-years
fit in memory.
"""

from __future__ import annotations

import numpy as np

from . import transformer as tx


def _march(shape: np.ndarray, ambient_c: np.ndarray, peak_pu: np.ndarray, step_min: float,
           spec: tx.TransformerSpec, need_aging: bool = True):
    """March the Clause 7 model over every column at once: mean aging factor, maximum hot spot
    and maximum top-oil temperature (deg C) per column."""
    r, n, m = spec.loss_ratio_r, spec.n, spec.m
    a_o = np.exp(-step_min / spec.tau_oil_min)
    a_w = np.exp(-step_min / spec.tau_winding_min)
    p = np.asarray(peak_pu, float)
    k0 = shape[0] * p
    to = spec.top_oil_rise_rated_k * ((k0 ** 2 * r + 1) / (r + 1)) ** n
    h = spec.hot_spot_gradient_rated_k * k0 ** (2 * m)
    acc = np.zeros_like(p)
    hs_max = np.full_like(p, -np.inf)
    to_max = np.full_like(p, -np.inf)
    for i in range(shape.shape[0]):
        k = shape[i] * p
        to_u = spec.top_oil_rise_rated_k * ((k ** 2 * r + 1) / (r + 1)) ** n
        h_u = spec.hot_spot_gradient_rated_k * k ** (2 * m)
        to = to_u + (to - to_u) * a_o
        h = h_u + (h - h_u) * a_w
        oil = ambient_c[i] + to
        hs = oil + h
        if need_aging:
            acc += tx.aging_factor(hs)
        np.maximum(hs_max, hs, out=hs_max)
        np.maximum(to_max, oil, out=to_max)
    return acc / shape.shape[0], hs_max, to_max


def mean_aging(shape: np.ndarray, ambient_c: np.ndarray, peak_pu: np.ndarray, step_min: float,
               spec: tx.TransformerSpec = tx.DISTRIBUTION_65C) -> tuple[np.ndarray, np.ndarray]:
    """Mean aging factor and maximum hot spot per column.

    shape: (T, N) load divided by its own annual peak (so its maximum is 1).
    ambient_c: (T, N) air temperature. peak_pu: (N,) peak loading as a multiple of nameplate.
    """
    a, hs_max, _ = _march(shape, ambient_c, peak_pu, step_min, spec)
    return a, hs_max


def limit_peak(shape: np.ndarray, ambient_c: np.ndarray, step_min: float, hot_spot_c: float = np.inf,
               top_oil_c: float = np.inf, iters: int = 40, spec: tx.TransformerSpec = tx.DISTRIBUTION_65C) -> np.ndarray:
    """The annual peak (x nameplate) at which the year's highest hot spot reaches hot_spot_c, or its
    highest top-oil temperature reaches top_oil_c, whichever comes first, for every column.
    Both maxima rise monotonically with the peak, so bisection applies. Results at the search
    bounds (0.3 and 5.0) mean the limit is not reached inside them."""
    lo = np.full(shape.shape[1], 0.3)
    hi = np.full(shape.shape[1], 5.0)
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        _, hs, oil = _march(shape, ambient_c, mid, step_min, spec, need_aging=False)
        ok = (hs <= hot_spot_c) & (oil <= top_oil_c)
        lo = np.where(ok, mid, lo)
        hi = np.where(ok, hi, mid)
    return 0.5 * (lo + hi)


def equal_life_peak(shape: np.ndarray, ambient_c: np.ndarray, step_min: float, iters: int = 40,
                    spec: tx.TransformerSpec = tx.DISTRIBUTION_65C, target: float = 1.0) -> np.ndarray:
    """p_star for every column: the annual peak (x nameplate) at which mean aging equals target."""
    lo = np.full(shape.shape[1], 0.3)
    hi = np.full(shape.shape[1], 5.0)
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        a, _ = mean_aging(shape, ambient_c, mid, step_min, spec)
        below = a < target
        lo = np.where(below, mid, lo)
        hi = np.where(below, hi, mid)
    return 0.5 * (lo + hi)


def sharing_terms(peaks: np.ndarray, p_ind: np.ndarray, group_peak: np.ndarray, p_group: np.ndarray):
    """Split the nameplate saving from sharing one transformer into its two factors.

    peaks, p_ind: (k, N) each member's annual peak and its own p_star (columns are groups).
    group_peak, p_group: (N,) the summed load's peak and its p_star.
    Returns cf (group peak over the sum of peaks), h (peak-weighted harmonic mean of the members'
    p_star) and saving (shared nameplate over the sum of separate nameplates). By construction
    saving = cf * h / p_group: coincidence lowers the peak, and h / p_group is the headroom the
    flatter summed load gives up.
    """
    separate = (peaks / p_ind).sum(axis=0)
    cf = group_peak / peaks.sum(axis=0)
    h = peaks.sum(axis=0) / separate
    saving = (group_peak / p_group) / separate
    return cf, h, saving


def longest_run_hours(shape: np.ndarray, frac: float, step_min: float) -> np.ndarray:
    """Longest run of consecutive steps at or above frac of the annual peak, per column, in hours."""
    above = shape >= frac
    best = np.zeros(shape.shape[1])
    run = np.zeros(shape.shape[1])
    for i in range(shape.shape[0]):
        run = np.where(above[i], run + 1, 0)
        best = np.maximum(best, run)
    return best * step_min / 60.0


def to_hourly(x: np.ndarray, steps_per_hour: int) -> np.ndarray:
    """Average a (T, ...) array of sub-hourly steps into hours."""
    t = x.shape[0] // steps_per_hour * steps_per_hour
    return x[:t].reshape(t // steps_per_hour, steps_per_hour, *x.shape[1:]).mean(axis=1)
