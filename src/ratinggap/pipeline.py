"""Run every track and write results/results.json and results/claims.json.

    python -m ratinggap.pipeline            # full run (about six minutes)
    python -m ratinggap.pipeline --figures  # also redraw docs/figures/*.png

claims.json is the flat list of every number FINDINGS.md quotes; the findings
file is rendered from docs/FINDINGS.template.md so prose cannot drift from results.
"""
from __future__ import annotations

import argparse
import json
import warnings
from pathlib import Path

import numpy as np

from . import __version__
from .attribution import attribute_station, summarize
from .falsify import run_all as falsify_lines
from .electrification import electrification_track, falsify_electrification
from .falsify import run_transformer as falsify_transformers
from .heat_balance import DRAKE, ampacity, conductor_temperature, convective_loss, radiative_loss
from .heat_balance import solar_gain_ieee, solar_geometry_ieee
from .ratings import (LINE_AZIMUTHS, METHODS, Assumptions, aar_wind_sweep, block_bootstrap_frac,
                      gap_summary, rate_station)
from .sag import ACSRSpan
from .transformer import (TransformerParams, annual_faa, equal_aging_peak, peak_for_hotspot_limit,
                          synthetic_load)
from .transient import simulate_year, time_constant
from .weather import STATIONS, load_all

ROOT = Path(__file__).resolve().parents[2]


def track1_validation() -> dict:
    """IEEE 738-2006 worked example: Drake, 100 C, 40 C ambient, 0.61 m/s, lat 30 N, 11:00 June 10."""
    alt, az = solar_geometry_ieee(30.0, 161, 11.0)
    qs = float(solar_gain_ieee(DRAKE, alt, az, 90.0))
    qc = float(convective_loss(DRAKE, 100.0, 40.0, 0.61, 90.0))
    qr = float(radiative_loss(DRAKE, 100.0, 40.0))
    i = float(ampacity(DRAKE, 100.0, 40.0, 0.61, 90.0, qs))
    return {"q_s": qs, "q_c": qc, "q_r": qr, "ampacity_a": i,
            "published": {"q_s": 22.45, "q_c": 81.93, "q_r": 39.1, "ampacity_a": 1025.0}}


def line_tracks(stations: dict) -> dict:
    a = Assumptions()
    span = ACSRSpan()
    design_sag = float(span.sag(a.t_max_c))
    out = {"design_sag_m": design_sag, "knee_point_c": span.knee_point_c(), "stations": {},
           "sag_creep_sensitivity": {}}
    for creep in (0.0, 3e-4, 6e-4):
        sp = ACSRSpan(al_creep_strain=creep)
        out["sag_creep_sensitivity"][f"{int(creep * 1e6)}ue"] = {
            "knee_point_c": sp.knee_point_c(),
            "extra_sag_75_to_100_m": float(sp.sag(100.0) - sp.sag(75.0)),
        }
    transient_cols = {"current": [], "t_a": [], "wind": [], "angle": [], "q_s": [], "tc_ss": []}
    for key, wx in stations.items():
        sr = rate_station(wx, DRAKE, a)
        fr = sr.frame
        elev = wx.attrs["station"].altitude_m
        st = {"design_ambient": sr.design_ambient,
              "static_rating_a": float(fr["static"].iloc[0]),
              "wind_measured_frac": float(wx["wind_measured"].mean()),
              "calm_frac": float((wx["wind_ms"] == 0).mean()),
              "september_calm_frac": float((wx.loc[wx["month"] == 9, "wind_ms"] == 0).mean()),
              "methods": {}}
        for m in METHODS:
            g = gap_summary(fr, m)
            g["ci95_frac_nonconservative"] = block_bootstrap_frac(fr, m)
            g["by_azimuth"] = {str(int(az)): gap_summary(fr[fr["line_azimuth"] == az], m)["frac_nonconservative"]
                               for az in LINE_AZIMUTHS}
            st["methods"][m] = g
        st["aar_wind_sweep"] = aar_wind_sweep(sr, wx)
        # Where the AAR is too high: when, and what was the weather.
        bad = fr["aar"] > fr["actual"]
        night = fr["q_s"] < 1.0
        st["aar_bad_profile"] = {
            "night_frac": float(night[bad].mean()),
            "wind_below_static_frac": float((fr["wind_ms"][bad] < a.wind_ms).mean()),
            "calm_frac": float((fr["wind_ms"][bad] == 0).mean()),
            "static_also_bad_frac": float((fr["static"] > fr["actual"])[bad].mean()),
        }
        for m in ("static", "aar"):
            st[f"attribution_{m}"] = summarize(attribute_station(sr, DRAKE, m))
        # Track 6: steady-state conductor temperature and sag at the AAR current.
        tc = conductor_temperature(DRAKE, fr["aar"].to_numpy(), fr["t_air_c"].to_numpy(),
                                   fr["wind_ms"].to_numpy(), fr["wind_angle"].to_numpy(),
                                   fr["q_s"].to_numpy(), elev)
        over = tc > a.t_max_c
        extra = span.sag(tc[over]) - design_sag if over.any() else np.array([0.0])
        st["aar_overtemp"] = {
            "frac_hours_over_mot": float(over.mean()),
            "median_tc_when_over": float(np.median(tc[over])) if over.any() else a.t_max_c,
            "p95_tc_when_over": float(np.quantile(tc[over], 0.95)) if over.any() else a.t_max_c,
            "max_tc": float(tc.max()),
            "median_extra_sag_m": float(np.median(extra)),
            "p95_extra_sag_m": float(np.quantile(extra, 0.95)),
            "max_extra_sag_m": float(extra.max()),
            "frac_hours_extra_sag_over_0p3m": float((span.sag(tc) - design_sag > 0.3).mean()),
        }
        tcs = conductor_temperature(DRAKE, fr["static"].to_numpy(), fr["t_air_c"].to_numpy(),
                                    fr["wind_ms"].to_numpy(), fr["wind_angle"].to_numpy(),
                                    fr["q_s"].to_numpy(), elev)
        st["static_overtemp"] = {"frac_hours_over_mot": float((tcs > a.t_max_c).mean()),
                                 "max_tc": float(tcs.max())}
        n = len(wx)
        for az in LINE_AZIMUTHS:
            sel = (fr["line_azimuth"] == az).to_numpy()
            transient_cols["current"].append(fr["aar"].to_numpy()[sel])
            transient_cols["t_a"].append(fr["t_air_c"].to_numpy()[sel])
            transient_cols["wind"].append(fr["wind_ms"].to_numpy()[sel])
            transient_cols["angle"].append(fr["wind_angle"].to_numpy()[sel])
            transient_cols["q_s"].append(fr["q_s"].to_numpy()[sel])
            transient_cols["tc_ss"].append(tc[sel])
        assert n == 8760
        out["stations"][key] = st

    # Track 5: thermal inertia. Integrate the whole year at the AAR current.
    cols = {k: np.column_stack(v) for k, v in transient_cols.items()}
    tmax, tmark = simulate_year(DRAKE, cols["current"], cols["t_a"], cols["wind"], cols["angle"],
                         cols["q_s"], dt_s=120.0)
    tmax = tmax[24:]  # drop the first day (initial condition)
    tmark = tmark[24:]
    ss = cols["tc_ss"][24:]
    thr = a.t_max_c + 5.0
    out["transient"] = {
        "time_constant_s_static_wind": time_constant(DRAKE, 0.5 * 765.0, 765.0, 36.0, 0.61, 90.0, 23.9,
                                                     float(conductor_temperature(DRAKE, 0.5 * 765.0, 36.0, 0.61, 90.0, 23.9)))[0],
        "time_constant_s_calm": time_constant(DRAKE, 0.5 * 765.0, 765.0, 36.0, 0.0, 90.0, 23.9,
                                              float(conductor_temperature(DRAKE, 0.5 * 765.0, 36.0, 0.0, 90.0, 23.9)))[0],
        "frac_hours_over_mot_plus5_steady": float((ss > thr).mean()),
        "frac_hours_over_mot_plus5_transient": float((tmax > thr).mean()),
        "frac_hours_over_mot_plus5_transient_at_hour_mark": float((tmark > thr).mean()),
        "per_station_transient_over_mot_plus5": {
            k: float((tmax[:, i * 4:(i + 1) * 4] > thr).mean()) for i, k in enumerate(STATIONS)},
    }
    return out


def transformer_track(stations: dict) -> dict:
    p = TransformerParams()
    out = {"params": p.__dict__, "stations": {}}
    for key, wx in stations.items():
        prof = synthetic_load(wx)
        amb = wx["t_air_c"].to_numpy()
        one = np.ones_like(prof)
        a30 = np.full_like(amb, p.rated_ambient_c)
        eq = {("cont", "30"): 1.0,
              ("cont", "act"): equal_aging_peak(one, amb, p),
              ("cyc", "30"): equal_aging_peak(prof, a30, p),
              ("cyc", "act"): equal_aging_peak(prof, amb, p)}
        lg = {k: np.log(v) for k, v in eq.items()}
        # Two-factor Shapley split of ln(equal-aging peak): load shape vs ambient.
        sh_amb = 0.5 * ((lg[("cont", "act")] - lg[("cont", "30")]) + (lg[("cyc", "act")] - lg[("cyc", "30")]))
        sh_load = 0.5 * ((lg[("cyc", "30")] - lg[("cont", "30")]) + (lg[("cyc", "act")] - lg[("cont", "act")]))
        f_cont, mx_cont = annual_faa(one, amb, 1.0, p)
        f_cyc, mx_cyc = annual_faa(prof, amb, 1.0, p)
        out["stations"][key] = {
            "load_factor": float(prof.mean()),
            "equal_aging_peak": eq[("cyc", "act")],
            "equal_aging_peak_rated_ambient": eq[("cyc", "30")],
            "equal_aging_continuous_actual_ambient": eq[("cont", "act")],
            "share_load_shape": float(sh_load / (sh_load + sh_amb)),
            "share_ambient": float(sh_amb / (sh_load + sh_amb)),
            "hotspot_110_peak": peak_for_hotspot_limit(prof, amb, 110.0, p),
            "hotspot_120_peak": peak_for_hotspot_limit(prof, amb, 120.0, p),
            "hotspot_140_peak": peak_for_hotspot_limit(prof, amb, 140.0, p),
            "nameplate_peak_annual_faa": f_cyc,
            "nameplate_peak_max_hotspot": mx_cyc,
            "continuous_nameplate_annual_faa": f_cont,
            "continuous_nameplate_max_hotspot": mx_cont,
        }
    return out


def flatten(d: dict, prefix: str = "") -> dict:
    flat = {}
    for k, v in d.items():
        key = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict):
            flat.update(flatten(v, key))
        elif isinstance(v, (list, tuple)) and v and all(isinstance(x, (int, float)) for x in v):
            for i, x in enumerate(v):
                flat[f"{key}.{i}"] = x
        else:
            flat[key] = v
    return flat


def run(figures: bool = False) -> dict:
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    stations = load_all()
    res = {
        "version": __version__,
        "data": {k: {"name": wx.attrs["station"].name, "climate": wx.attrs["station"].climate,
                     "latitude": wx.attrs["station"].latitude, "source": wx.attrs["source"]}
                 for k, wx in stations.items()},
        "track1": track1_validation(),
        "lines": line_tracks(stations),
        "transformers": transformer_track(stations),
        "falsify_lines": falsify_lines(stations),
        "falsify_transformers": falsify_transformers(stations),
    }
    # Track 9: new EV and heat pump load on a service transformer, full year vs design days.
    res["electrification"] = electrification_track(stations, draws=30)
    res["falsify_electrification"] = falsify_electrification(stations, draws=10,
                                                             baseline=res["electrification"])
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "results.json").write_text(json.dumps(res, indent=1, default=float) + "\n")
    claims = {k: v for k, v in flatten(res).items() if isinstance(v, (int, float, bool, type(None), str))}
    (ROOT / "results" / "claims.json").write_text(json.dumps(claims, indent=1, sort_keys=True, default=float) + "\n")
    if figures:
        from .figures import draw_all

        draw_all(stations, res, ROOT / "docs" / "figures")
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--figures", action="store_true")
    args = ap.parse_args()
    run(args.figures)
    from .findings import render

    render(ROOT)
    print("wrote results/results.json, results/claims.json, FINDINGS.md, README.md")


if __name__ == "__main__":
    main()
