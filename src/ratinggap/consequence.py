"""Consequence layer: does an unsafe hour ever become an overheated conductor?

For a line whose demand follows a temperature-driven load shape and peaks at `peak_multiple`
times its static rating, compare two operating rules:

    static-operated   I = min(demand, SLR)
    AAR-operated      I = min(demand, AAR)      (the operator uses AAR headroom when demand needs it)

and compute the steady-state conductor temperature each hour under that hour's weather.
An exceedance is an hour where I > DLR, which is the same as conductor temperature above
the 75 deg C limit. Reported per line-year (pooled over orientations): exceedance share,
degree-hours above the limit, and the maximum steady-state temperature reached.
Hourly weather is held constant within the hour; with Drake's thermal time constant of
roughly 10 to 20 minutes, steady state is a reasonable reading of a full calm hour.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import aar, physics
from .static_error import Case, _hourly_inputs

TEMP_CEILING_C = 500.0
PEAK_QUANTILE = 0.95  # "peak hours" = the top 5% of hours by modelled demand


def evaluate(meta: dict, df: pd.DataFrame, case: Case, azimuth_deg: float, load_frac: np.ndarray,
             peak_multiples=(1.0, 1.2), temps_out: dict | None = None) -> list[dict]:
    """temps_out, if given, receives the conductor temperature of every overheated hour, keyed by
    (peak_multiple, rule, azimuth_deg); the returned rows are the same either way."""
    lines = aar.evaluate(meta, df, case, azimuth_deg)
    span = physics.make_span(case.conductor, case.eps, case.alpha, meta["latitude"], meta["longitude"],
                             meta["elevation_m"], azimuth_deg)
    wind, wdir = _hourly_inputs(df, span, case.calm_ms, case.unknown_dir)
    time = df.time_utc.to_numpy()
    ambient = df.ambient_c.to_numpy(float)
    model = physics.thermal_model(span, time, ambient, wind, wdir, ghi_wm2=df.ghi_wm2.to_numpy(float))
    slr, aar_r, dlr = lines.slr.to_numpy(), lines.aar.to_numpy(), lines.dlr.to_numpy()
    peak = load_frac >= np.quantile(load_frac, PEAK_QUANTILE)
    uplift = {
        "aar_uplift_peak_sum": float((aar_r[peak] / slr[peak] - 1).sum()),
        "dlr_uplift_peak_sum": float((dlr[peak] / slr[peak] - 1).sum()),
        "safe_aar_uplift_peak_sum": float((np.minimum(aar_r[peak], dlr[peak]) / slr[peak] - 1).sum()),
        "aar_uplift_all_sum": float((aar_r / slr - 1).sum()),
        "dlr_uplift_all_sum": float((dlr / slr - 1).sum()),
        "peak_steps": int(peak.sum()),
        "aar_unsafe_peak_steps": int((aar_r[peak] > dlr[peak]).sum()),
    }
    out = []
    for m in peak_multiples:
        demand = m * load_frac * slr
        for rule, cap in (("static", slr), ("aar", aar_r)):
            current = np.minimum(demand, cap)
            exceed = current > dlr
            temp = np.full(len(df), np.nan)
            if exceed.any():
                # bracket from ambient upward: below ambient the IEEE natural-convection term is undefined
                temp_all = np.asarray(model.compute_conductor_temperature(
                    current, min_temperature=ambient, max_temperature=TEMP_CEILING_C, tolerance=0.05), dtype=float)
                temp = np.where(exceed, temp_all, np.nan)
            if temps_out is not None:
                temps_out[(m, rule, azimuth_deg)] = temp[exceed]
            over = np.nan_to_num(temp - case.tmax_c, nan=0.0)
            out.append({
                "azimuth_deg": azimuth_deg, "peak_multiple": m, "rule": rule,
                "steps": len(df),
                "exceed_steps": int(exceed.sum()),
                "degree_steps_over": float(over.sum()),
                "max_temp_c": float(np.nanmax(temp)) if exceed.any() else float("nan"),
                "exceed_night_steps": int((exceed & ~lines.sun_up.to_numpy()).sum()),
                "mean_load_frac_in_exceed": float(load_frac[exceed].mean()) if exceed.any() else float("nan"),
                "unsafe_steps_unloaded": int((dlr < cap).sum()),
                **uplift,
            })
    return out


def summarize(rows: list[dict], step_hours: float) -> pd.DataFrame:
    d = pd.DataFrame(rows)
    g = d.groupby(["peak_multiple", "rule"])
    s = g.agg(steps=("steps", "sum"), exceed=("exceed_steps", "sum"), degree_steps=("degree_steps_over", "sum"),
              max_temp_c=("max_temp_c", "max"), night=("exceed_night_steps", "sum"),
              unsafe_unloaded=("unsafe_steps_unloaded", "sum"), n_lines=("azimuth_deg", "nunique"),
              peak_steps=("peak_steps", "sum"), aar_up_pk=("aar_uplift_peak_sum", "sum"),
              dlr_up_pk=("dlr_uplift_peak_sum", "sum"), safe_up_pk=("safe_aar_uplift_peak_sum", "sum"),
              aar_up_all=("aar_uplift_all_sum", "sum"), dlr_up_all=("dlr_uplift_all_sum", "sum"),
              aar_unsafe_pk=("aar_unsafe_peak_steps", "sum")).reset_index()
    s["aar_uplift_peak"] = s.aar_up_pk / s.peak_steps
    s["dlr_uplift_peak"] = s.dlr_up_pk / s.peak_steps
    s["aar_uplift_all"] = s.aar_up_all / s.steps
    s["dlr_uplift_all"] = s.dlr_up_all / s.steps
    s["aar_capture_peak"] = s.safe_up_pk / s.dlr_up_pk.where(s.dlr_up_pk > 0)
    s["aar_unsafe_share_peak"] = s.aar_unsafe_pk / s.peak_steps
    s["exceed_share"] = s.exceed / s.steps
    s["unsafe_share_unloaded"] = s.unsafe_unloaded / s.steps
    s["coincidence_factor"] = s.exceed / s.unsafe_unloaded.where(s.unsafe_unloaded > 0)
    s["degree_hours_per_line_year"] = s.degree_steps * step_hours / s.n_lines * (8760.0 / (s.steps / s.n_lines * step_hours))
    s["exceed_hours_per_line_year"] = s.exceed * step_hours / s.n_lines * (8760.0 / (s.steps / s.n_lines * step_hours))
    s["night_share_of_exceed"] = s.night / s.exceed.where(s.exceed > 0)
    return s.drop(columns=["steps", "degree_steps", "night", "unsafe_unloaded", "peak_steps", "aar_up_pk",
                           "dlr_up_pk", "safe_up_pk", "aar_up_all", "dlr_up_all", "aar_unsafe_pk"])
