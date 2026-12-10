"""Consequence layer: exceedances for lines carrying temperature-driven load.

Matched pairs (weather file, balancing-area load shape):
  ERCO  Houston TMY3, Austin 2016-17 station
  FPL   Orlando TMY3, Orlando 2016-17 station
  CISO  San Francisco TMY3, Berkeley 2016-17 station

Outputs results/consequence_by_case.csv, results/consequence_headline.json, results/load_models.json
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from ratinggap import consequence, load_shape, weather
from ratinggap import static_error as se
from ratinggap.assets import DRAKE

ROOT = Path(__file__).resolve().parents[1]
BRACKETS = {"pessimistic": dict(calm_ms=se.CALM_LOW_MS, unknown_dir="parallel"),
            "optimistic": dict(calm_ms=se.CALM_HIGH_MS, unknown_dir="perpendicular")}
PAIRS = [("ERCO", "tmy3", "houston", "TMY3"), ("ERCO", "bdg2", "austin_tx", 2016), ("ERCO", "bdg2", "austin_tx", 2017),
         ("FPL", "tmy3", "orlando", "TMY3"), ("FPL", "bdg2", "orlando_fl", 2016), ("FPL", "bdg2", "orlando_fl", 2017),
         ("CISO", "tmy3", "san_francisco", "TMY3"), ("CISO", "bdg2", "berkeley_ca", 2016), ("CISO", "bdg2", "berkeley_ca", 2017)]


FLAGGED = ("austin_tx",)  # >10% of hours with wind but no direction; see aar_headline.json "flagged"


def _rng(s, nd=1):
    s = pd.Series(s).dropna()
    return [round(float(s.min()), nd), round(float(s.max()), nd)]


def headline(res: pd.DataFrame, r2: dict) -> dict:
    clean = res[~res.site_id.isin(FLAGGED)]
    h = {"case": "Drake 75 C, e = a = 0.5, 4 azimuths; demand follows a fitted temperature-driven load shape and peaks "
                 "at the stated multiple of the static rating",
         "load_model_r2": {ba: round(v, 4) for ba, v in r2.items()},
         "flagged_excluded": list(FLAGGED)}
    for b in BRACKETS:
        c = clean[clean.bracket == b]
        k = ["site_id", "year"]
        st1 = c[(c.rule == "static") & (c.peak_multiple == 1.0)].set_index(k)
        st12 = c[(c.rule == "static") & (c.peak_multiple == 1.2)].set_index(k)
        aa12 = c[(c.rule == "aar") & (c.peak_multiple == 1.2)].set_index(k)
        has = st12.exceed_hours_per_line_year > 0
        h[b] = {
            "static_peak1_exceed_hours": _rng(st1.exceed_hours_per_line_year),
            "static_peak1_coincidence_factor": _rng(st1.coincidence_factor, 3),
            "static_peak12_exceed_hours": _rng(st12.exceed_hours_per_line_year),
            "aar_peak12_exceed_hours": _rng(aa12.exceed_hours_per_line_year),
            "aar_peak12_coincidence_factor": _rng(aa12.coincidence_factor, 3),
            "unloaded_unsafe_ratio_aar_over_static": _rng((aa12.unsafe_share_unloaded /
                                                           st12.unsafe_share_unloaded.where(st12.unsafe_share_unloaded > 0)), 1),
            "exceed_hours_ratio_aar_over_static_peak12": _rng((aa12.exceed_hours_per_line_year / st12.exceed_hours_per_line_year)[has], 2),
            "degree_hours_ratio_aar_over_static_peak12": _rng((aa12.degree_hours_per_line_year / st12.degree_hours_per_line_year)[has], 2),
            "aar_peak12_max_temp_c": round(float(aa12.max_temp_c.max()), 1),
            "static_peak12_max_temp_c": round(float(st12.max_temp_c.max()), 1),
        }
        pk = c[(c.rule == "aar") & (c.peak_multiple == 1.0)]
        h[b]["aar_uplift_all"] = _rng(pk.aar_uplift_all, 3)
        h[b]["aar_uplift_peak"] = _rng(pk.aar_uplift_peak, 3)
        h[b]["dlr_uplift_peak"] = _rng(pk.dlr_uplift_peak, 3)
        h[b]["aar_capture_peak"] = _rng(pk.aar_capture_peak, 3)
        h[f"peak_hours_{b}"] = {
            f"{r.site_id}_{r.year}": {"aar_uplift_all": round(float(r.aar_uplift_all), 3),
                                      "aar_uplift_peak": round(float(r.aar_uplift_peak), 3),
                                      "dlr_uplift_all": round(float(r.dlr_uplift_all), 3),
                                      "dlr_uplift_peak": round(float(r.dlr_uplift_peak), 3),
                                      "aar_capture_peak": round(float(r.aar_capture_peak), 3),
                                      "aar_unsafe_share_peak": round(float(r.aar_unsafe_share_peak), 4)}
            for r in res[(res.rule == "aar") & (res.peak_multiple == 1.0) & (res.bracket == b)].itertuples()}
    fl = res[res.site_id.isin(FLAGGED) & (res.bracket == "pessimistic") & (res.peak_multiple == 1.2)]
    h["flagged_pessimistic_peak12_exceed_hours"] = {f"{r.site_id}_{r.year}_{r.rule}": round(float(r.exceed_hours_per_line_year), 1)
                                                    for r in fl.itertuples()}
    return h


def main():
    models = {ba: load_shape.fit(ba) for ba in load_shape.TZ}
    tmy = {s.site_id: s for s in weather.load_manifest(which=None)}
    frames = []
    for ba, src, sid, year in PAIRS:
        meta, df = weather.load_site(tmy[sid]) if src == "tmy3" else weather.load_bdg2(sid, year)
        frac = load_shape.load_fraction(models[ba], df.time_utc.to_numpy(), df.ambient_c.to_numpy())
        for b, kw in BRACKETS.items():
            case = se.Case(DRAKE, 0.5, 0.5, 75.0, **kw)
            rows = [r for az in se.AZIMUTHS_DEG for r in consequence.evaluate(meta, df, case, az, frac)]
            s = consequence.summarize(rows, step_hours=1.0)
            s.insert(0, "bracket", b); s.insert(0, "year", str(year)); s.insert(0, "site_id", sid)
            s.insert(0, "source", src); s.insert(0, "ba", ba)
            frames.append(s)
        print(ba, sid, year, flush=True)
    res = pd.concat(frames, ignore_index=True)
    res.to_csv(ROOT / "results" / "consequence_by_case.csv", index=False, float_format="%.6f")
    (ROOT / "results" / "load_models.json").write_text(json.dumps(
        {ba: {"r2": round(m.r2, 4), "n_hours": m.n} for ba, m in models.items()}, indent=2) + "\n")

    h = headline(res, {ba: m.r2 for ba, m in models.items()})
    (ROOT / "results" / "consequence_headline.json").write_text(json.dumps(h, indent=2) + "\n")
    print(json.dumps(h, indent=2))
    print(res.round(4).to_string())


if __name__ == "__main__":
    import sys
    if "--headline-only" in sys.argv:
        res = pd.read_csv(ROOT / "results" / "consequence_by_case.csv", dtype={"year": str})
        r2 = {k: v["r2"] for k, v in json.loads((ROOT / "results" / "load_models.json").read_text()).items()}
        h = headline(res, r2)
        (ROOT / "results" / "consequence_headline.json").write_text(json.dumps(h, indent=2) + "\n")
        print(json.dumps({k: v for k, v in h.items() if not k.startswith("peak_hours")}, indent=2))
    else:
        main()
