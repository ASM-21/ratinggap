"""Track 7: distribution transformer nameplate versus thermal reality (IEEE C57.91 Clause 7).

A transformer's nameplate kVA is a continuous load at 30 deg C average ambient
that holds the winding hot spot at 110 deg C, where insulation ages at the
"normal" rate (aging acceleration factor F_AA = 1). Real distribution
transformers see neither a continuous load nor a 30 deg C day.

Thermal model (exponential top-oil and hot-spot responses, Clause 7):

    dTO_U = dTO_R * ((K^2 R + 1) / (R + 1))^n      ultimate top-oil rise
    tau_TO d(dTO)/dt = dTO_U - dTO
    dH_U  = dH_R * K^(2m)                           ultimate hot-spot gradient
    tau_w  d(dH)/dt  = dH_U - dH
    theta_H = theta_A + dTO + dH
    F_AA = exp(15000/383 - 15000/(theta_H + 273))

Parameters are typical values for a 65 deg C rise, ONAN (oil-natural,
air-natural) distribution transformer as tabulated in the guide's examples;
they are assumptions, and Track 8 varies them.

The load profile is synthetic and labelled as such (no public residential
feeder metering was reachable from the build environment): a two-peak
residential day whose daily peak scales with heating and cooling degrees. Its
parameters are explicit so the analysis can be rerun on real interval data.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class TransformerParams:
    d_to_r: float = 55.0  # rated top-oil rise over ambient, K
    d_h_r: float = 25.0  # rated hot-spot rise over top oil, K
    r_loss: float = 4.0  # load loss / no-load loss at rated load
    n: float = 0.8  # oil exponent, ONAN
    m: float = 0.8  # winding exponent, ONAN
    tau_to_h: float = 3.0  # top-oil time constant, hours
    tau_w_h: float = 0.08  # winding time constant, hours (~5 min)
    rated_ambient_c: float = 30.0


def aging_factor(theta_h):
    return np.exp(15000.0 / 383.0 - 15000.0 / (np.asarray(theta_h, dtype=float) + 273.0))


def steady_hot_spot(k, theta_a, p: TransformerParams = TransformerParams()):
    k = np.asarray(k, dtype=float)
    d_to = p.d_to_r * ((k**2 * p.r_loss + 1) / (p.r_loss + 1)) ** p.n
    return np.asarray(theta_a, dtype=float) + d_to + p.d_h_r * k ** (2 * p.m)


def simulate(load_pu, theta_a, p: TransformerParams = TransformerParams(), dt_h: float = 1 / 12):
    """Hot-spot temperature through hourly series (columns = scenarios), 5-minute steps.

    Load and ambient are held within each hour. Both first-order responses are
    linear in their ultimate rises, so they are computed exactly as recursive
    filters (scipy.signal.lfilter), which makes a full year a single vectorized call.

    Returns (theta_h hourly mean, theta_h hourly max, F_AA hourly mean), each (hours, k).
    """
    from scipy.signal import lfilter, lfilter_zi

    load = np.atleast_2d(np.asarray(load_pu, dtype=float).T).T
    amb = np.atleast_2d(np.asarray(theta_a, dtype=float).T).T * np.ones_like(load)
    n_h, k_cols = load.shape
    sub = int(round(1.0 / dt_h))
    k = np.repeat(load, sub, axis=0)
    a = np.repeat(amb, sub, axis=0)
    d_to_u = p.d_to_r * ((k**2 * p.r_loss + 1) / (p.r_loss + 1)) ** p.n
    d_h_u = p.d_h_r * k ** (2 * p.m)

    def first_order(u, tau):
        alpha = 1.0 - np.exp(-dt_h / tau)
        b, den = [alpha], [1.0, -(1.0 - alpha)]
        zi = lfilter_zi(b, den)[:, None] * u[0][None, :]  # start in steady state
        y, _ = lfilter(b, den, u, axis=0, zi=zi)
        return y

    th = a + first_order(d_to_u, p.tau_to_h) + first_order(d_h_u, p.tau_w_h)
    th3 = th.reshape(n_h, sub, k_cols)
    return th3.mean(axis=1), th3.max(axis=1), aging_factor(th3).mean(axis=1)


@dataclass(frozen=True)
class LoadShape:
    """Synthetic residential load. All values per unit of the year's peak hour."""

    balance_c: float = 18.0  # daily mean temperature with no heating or cooling
    cooling_per_c: float = 0.06  # daily peak rise per degree above balance
    heating_per_c: float = 0.02  # daily peak rise per degree below balance
    # Normalized 24-hour shape (local hour 0..23): night trough, morning shoulder, evening peak.
    shape: tuple = (0.55, 0.50, 0.47, 0.46, 0.47, 0.52, 0.62, 0.72, 0.72, 0.68, 0.66, 0.67,
                    0.69, 0.71, 0.74, 0.79, 0.87, 0.95, 1.00, 0.99, 0.94, 0.85, 0.74, 0.63)


def synthetic_load(wx: pd.DataFrame, ls: LoadShape = LoadShape()) -> np.ndarray:
    """Hourly load (per unit of the annual peak) driven by the station's own weather."""
    daily_mean = wx.groupby("day")["t_air_c"].transform("mean").to_numpy()
    scale = (1.0 + ls.cooling_per_c * np.maximum(daily_mean - ls.balance_c, 0.0)
             + ls.heating_per_c * np.maximum(ls.balance_c - daily_mean, 0.0))
    prof = np.asarray(ls.shape)[wx["hour"].to_numpy()] * scale
    return prof / prof.max()


def equal_aging_peak(profile, theta_a, p: TransformerParams = TransformerParams(),
                     target_faa: float = 1.0, lo: float = 0.3, hi: float = 3.0, rounds=3, grid=17):
    """Peak load (per unit of nameplate) at which the year's mean F_AA equals target.

    Each round simulates a grid of candidate scales in one vectorized pass and
    narrows the bracket to the two grid points around the target; three rounds
    of 17 points resolve the peak to better than 1e-4 per unit.
    """
    profile = np.asarray(profile, dtype=float)
    theta_a = np.asarray(theta_a, dtype=float)
    for _ in range(rounds):
        scales = np.linspace(lo, hi, grid)
        _, _, f = simulate(profile[:, None] * scales[None, :], theta_a[:, None], p)
        mean_f = f.mean(axis=0)
        i = int(np.searchsorted(mean_f, target_faa))
        i = min(max(i, 1), grid - 1)
        lo, hi = scales[i - 1], scales[i]
    # Log-linear interpolation inside the final bracket (F_AA is near-exponential in load).
    f_lo, f_hi = mean_f[i - 1], mean_f[i]
    w = (np.log(target_faa) - np.log(f_lo)) / (np.log(f_hi) - np.log(f_lo))
    return float(lo + w * (hi - lo))


def annual_faa(profile, theta_a, peak_pu, p: TransformerParams = TransformerParams()):
    _, mx, f = simulate(np.asarray(profile, dtype=float) * peak_pu, theta_a, p)
    return float(f.mean()), float(np.max(mx))


def peak_for_hotspot_limit(profile, theta_a, limit_c: float, p: TransformerParams = TransformerParams(),
                           lo: float = 0.3, hi: float = 3.0, rounds=3, grid=17):
    """Peak load (per unit) at which the year's hottest 5-minute hot spot equals limit_c."""
    profile = np.asarray(profile, dtype=float)
    theta_a = np.asarray(theta_a, dtype=float)
    for _ in range(rounds):
        scales = np.linspace(lo, hi, grid)
        _, mx, _ = simulate(profile[:, None] * scales[None, :], theta_a[:, None], p)
        peak = mx.max(axis=0)
        i = int(np.searchsorted(peak, limit_c))
        i = min(max(i, 1), grid - 1)
        lo, hi = scales[i - 1], scales[i]
    w = (limit_c - peak[i - 1]) / (peak[i] - peak[i - 1])
    return float(lo + w * (hi - lo))
