"""Track 8: try to break the headline.

Each scenario changes one analyst choice the headline rests on and reruns the
line-rating comparison at all three stations. A claim survives only if it holds
in every scenario; where it does not, FINDINGS.md says so and narrows the claim.

Claims under test (L = line, from Tracks 3 and 4):

* L1  static ratings are conservative in at least 97% of hours;
* L2  the ambient-adjusted rating is above the actual capability in more hours
      than the static rating is;
* L3  wind (speed plus angle) carries at least 90% of the shortfall in the hours
      where the static rating is too high.
"""
from __future__ import annotations

from dataclasses import replace

import numpy as np
import pandas as pd

from .attribution import attribute_station, summarize
from .heat_balance import CONDUCTORS, DRAKE
from .ratings import Assumptions, gap_summary, rate_station

BASE = Assumptions()


def _calm_fill(wx: pd.DataFrame, speed: float) -> pd.DataFrame:
    out = wx.copy()
    out.attrs = dict(wx.attrs)
    calm = out["wind_ms"] < speed
    out.loc[calm, "wind_ms"] = speed
    # A calm report carries no direction; spread the filled hours over all angles.
    rng = np.random.default_rng(11)
    out.loc[calm, "wind_dir_deg"] = rng.uniform(0, 360, int(calm.sum()))
    return out


SCENARIOS = {
    "baseline": {},
    "calm reported as 0.5 m/s": {"calm_fill": 0.5},
    "calm reported as 1.0 m/s": {"calm_fill": 1.0},
    "calm reported as 1.5 m/s (3 knots)": {"calm_fill": 1.5},
    "wind angle at least 45 deg": {"a": {"angle_policy": "min45"}},
    "wind always perpendicular": {"a": {"angle_policy": "perpendicular"}},
    "station wind x0.7 (sheltered span)": {"a": {"wind_scale": 0.7}},
    "station wind x1.3 (exposed span)": {"a": {"wind_scale": 1.3}},
    "max operating temp 100 C": {"a": {"t_max_c": 100.0}},
    "max operating temp 50 C": {"a": {"t_max_c": 50.0}},
    "national design ambient 40 C": {"a": {"national_ambient_c": 40.0}},
    "design ambient 5 C below station max": {"a": {"ambient_offset_c": -5.0}},
    "static wind 1.0 m/s": {"a": {"wind_ms": 1.0}},
    "ground albedo 0.2": {"a": {"albedo": 0.2}},
    "smaller conductor (Linnet)": {"cond": "linnet"},
    "larger conductor (Falcon)": {"cond": "falcon"},
    "measured-wind hours only": {"measured_only": True},
    "source months before 2000 only": {"before_year": 2000},
}


def run_scenario(stations: dict, spec: dict) -> dict:
    a = replace(BASE, **spec.get("a", {}))
    cond = CONDUCTORS[spec.get("cond", "drake")]
    rows = {}
    for key, wx in stations.items():
        if "calm_fill" in spec:
            wx = _calm_fill(wx, spec["calm_fill"])
        sr = rate_station(wx, cond, a)
        fr = sr.frame
        if spec.get("measured_only"):
            sr.frame = fr = fr[fr["wind_measured"]].reset_index(drop=True)
        if "before_year" in spec:
            sr.frame = fr = fr[fr["source_year"] < spec["before_year"]].reset_index(drop=True)
        st = gap_summary(fr, "static")
        aar = gap_summary(fr, "aar")
        summ = summarize(attribute_station(sr, cond, "static"))
        sh = summ["share_of_shortfall"]
        rows[key] = {
            "static_nonconservative": st["frac_nonconservative"],
            "aar_nonconservative": aar["frac_nonconservative"],
            "static_median_headroom": st["median_headroom_ratio"],
            "wind_share_of_static_shortfall": sh["wind_speed"] + sh["wind_angle"],
            "L1": st["frac_nonconservative"] <= 0.03,
            "L2": aar["frac_nonconservative"] > st["frac_nonconservative"],
            # Untested (None) when every shortfall hour had an undefined decomposition;
            # vacuously true when there were no shortfall hours at all.
            "L3": (None if summ["n_shortfall_rows"] == 0 and summ["rows_dropped_nonfinite"] > 0
                   else bool((sh["wind_speed"] + sh["wind_angle"]) >= 0.90
                             or summ["n_shortfall_rows"] == 0)),
            "shortfall_rows_dropped_nonfinite": summ["rows_dropped_nonfinite"],
        }
    return rows


def run_all(stations: dict) -> dict:
    res = {name: run_scenario(stations, spec) for name, spec in SCENARIOS.items()}
    verdict = {}
    for claim in ("L1", "L2", "L3"):
        fails = [f"{s} @ {k}" for s, rows in res.items() for k, r in rows.items() if r[claim] is False]
        untested = [f"{s} @ {k}" for s, rows in res.items() for k, r in rows.items() if r[claim] is None]
        verdict[claim] = {"holds_everywhere": not fails, "failures": fails, "untested": untested,
                          "n_failures": len(fails), "n_untested": len(untested)}
    cases = [r for rows in res.values() for r in rows.values()]
    verdict["n_scenarios"] = len(res) - 1  # baseline is not a change
    verdict["n_cases"] = len(cases)
    verdict["max_static_nonconservative"] = max(r["static_nonconservative"] for r in cases)
    verdict["min_aar_minus_static"] = min(r["aar_nonconservative"] - r["static_nonconservative"] for r in cases)
    return {"scenarios": res, "verdict": verdict}


TRANSFORMER_SCENARIOS = {
    "baseline": {},
    "top-oil time constant 2 h": {"p": {"tau_to_h": 2.0}},
    "top-oil time constant 5 h": {"p": {"tau_to_h": 5.0}},
    "loss ratio R = 3": {"p": {"r_loss": 3.0}},
    "loss ratio R = 6": {"p": {"r_loss": 6.0}},
    "exponents n = m = 1.0": {"p": {"n": 1.0, "m": 1.0}},
    "heating-dominated load": {"ls": {"cooling_per_c": 0.01, "heating_per_c": 0.05}},
    "flatter load (night floor 0.75)": {"flat": 0.75},
}


def run_transformer(stations: dict) -> dict:
    from .transformer import (LoadShape, TransformerParams, equal_aging_peak,
                              peak_for_hotspot_limit, synthetic_load)

    out = {}
    for name, spec in TRANSFORMER_SCENARIOS.items():
        p = replace(TransformerParams(), **spec.get("p", {}))
        ls = replace(LoadShape(), **spec.get("ls", {}))
        if "flat" in spec:
            shp = np.asarray(ls.shape)
            shp = spec["flat"] + (1 - spec["flat"]) * (shp - shp.min()) / (shp.max() - shp.min())
            ls = replace(ls, shape=tuple(shp))
        rows = {}
        for key, wx in stations.items():
            prof = synthetic_load(wx, ls)
            amb = wx["t_air_c"].to_numpy()
            rows[key] = {
                "equal_aging_peak": equal_aging_peak(prof, amb, p),
                "hotspot_120_peak": peak_for_hotspot_limit(prof, amb, 120.0, p),
                "hotspot_140_peak": peak_for_hotspot_limit(prof, amb, 140.0, p),
            }
            rows[key]["T1_conservative"] = rows[key]["hotspot_120_peak"] > 1.0
            rows[key]["T2_hotspot_binds"] = rows[key]["hotspot_140_peak"] < rows[key]["equal_aging_peak"]
        out[name] = rows
    verdict = {}
    for claim in ("T1_conservative", "T2_hotspot_binds"):
        fails = [f"{s} @ {k}" for s, rows in out.items() for k, r in rows.items() if not r[claim]]
        verdict[claim] = {"holds_everywhere": not fails, "failures": fails, "n_failures": len(fails)}
    verdict["n_scenarios"] = len(out) - 1
    return {"scenarios": out, "verdict": verdict}


__all__ = ["SCENARIOS", "TRANSFORMER_SCENARIOS", "run_all", "run_scenario", "run_transformer", "DRAKE"]
