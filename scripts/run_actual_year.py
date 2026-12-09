"""Session 2: does typical-year weather hide unsafe hours, and how much does the wind source matter?

Three weather sources, one rating case (Drake, 75 C, emissivity = absorptivity = 0.5, four line
azimuths pooled, static 40 C / 0.61 m/s perpendicular / 1000 W/m2):

  tmy3     typical-year airport files (Phoenix and Orlando, the metros with BDG2 actual years)
  bdg2     actual-year 2016 and 2017 airport-station data for five metros, solar from cloud cover
  nsrdb    actual-year 2017 reanalysis at eight SURFRAD locations, wind at 2 m and log-law
           corrected to 10 m

Station sources are bracketed: "pessimistic" reads calms as 0 m/s and unknown directions as
parallel to the line; "optimistic" reads calms as 1.03 m/s and unknown directions as
perpendicular. Reanalysis wind has no calm reports, so it gives a point value.

Outputs: results/actual_year_by_case.csv and results/actual_year_headline.json
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ratinggap import physics, weather
from ratinggap import static_error as se
from ratinggap.assets import DRAKE

ROOT = Path(__file__).resolve().parents[1]
TMAX_C = 75.0
PESS = dict(calm_ms=se.CALM_LOW_MS, unknown_dir="parallel")
OPT = dict(calm_ms=se.CALM_HIGH_MS, unknown_dir="perpendicular")
CALM_ONLY = dict(calm_ms=se.CALM_LOW_MS, unknown_dir="perpendicular")  # like-for-like with TMY3, which has no missing directions
HOT_C = 35.0


def run_one(meta, df, bracket: str, **case_kw) -> dict:
    case = se.Case(DRAKE, 0.5, 0.5, TMAX_C, **case_kw)
    lines = pd.concat([se.evaluate(meta, df, case, az) for az in se.AZIMUTHS_DEG])
    return {"bracket": bracket, "n_steps": len(df), **se.summarize(lines)}


def rows():
    out = []
    tmy = {s.site_id: s for s in weather.load_manifest(which=None)}
    for sid, metro in (("phoenix", "Phoenix-Tempe AZ"), ("orlando", "Orlando FL")):
        meta, df = weather.load_site(tmy[sid])
        extra = {"calm_share": float(df.calm.mean()), "calm_hot_share": float((df.calm & (df.ambient_c >= HOT_C)).mean())}
        for name, kw in (("pessimistic", PESS), ("optimistic", OPT)):
            out.append({"source": "tmy3", "site_id": sid, "metro": metro, "year": "TMY3",
                        "climate": meta["climate"], **extra, **run_one(meta, df, name, **kw)})
    metro_of = {"tempe_az": "Phoenix-Tempe AZ", "orlando_fl": "Orlando FL"}
    for sid in weather.bdg2_sites().site_id:
        for year in (2016, 2017):
            meta, df = weather.load_bdg2(sid, year)
            base = {"source": "bdg2", "site_id": sid, "metro": metro_of.get(sid, meta["metro"]), "year": str(year),
                    "climate": meta["climate"], "calm_share": float(df.calm.mean()),
                    "dir_unknown_share": float(df.dir_unknown.mean()),
                    "calm_hot_share": float((df.calm & (df.ambient_c >= HOT_C)).mean())}
            for name, kw in (("pessimistic", PESS), ("pessimistic_calm_only", CALM_ONLY), ("optimistic", OPT)):
                out.append({**base, **run_one(meta, df, name, **kw)})
            clear = df.copy()
            clear["ghi_wm2"] = physics.ieee_clear_sky_ghi(meta["latitude"], meta["longitude"], 0.0,
                                                          df.time_utc.to_numpy())
            out.append({**base, **run_one(meta, clear, "pessimistic_clear_sky", **PESS)})
            print(sid, year, flush=True)
    for sid in weather.nsrdb_sites().site_id:
        for label, h in (("2m_raw", None), ("10m_loglaw", weather.CONDUCTOR_HEIGHT_M)):
            meta, df = weather.load_nsrdb(sid, to_height_m=h)
            out.append({"source": "nsrdb", "site_id": sid, "metro": sid, "year": "2017", "climate": meta["climate"],
                        "wind_height": label, **run_one(meta, df, "point", **OPT)})
        print(sid, flush=True)
    return pd.DataFrame(out)


def headline(r: pd.DataFrame) -> dict:
    def u(src, sid, year, bracket):
        q = r[(r.source == src) & (r.site_id == sid) & (r.year == year) & (r.bracket == bracket)]
        return round(float(q.unsafe_share.iloc[0]), 4)

    pairs = {}
    for tmy_id, bdg_id in (("phoenix", "tempe_az"), ("orlando", "orlando_fl")):
        pairs[tmy_id] = {
            "tmy3": [u("tmy3", tmy_id, "TMY3", "optimistic"), u("tmy3", tmy_id, "TMY3", "pessimistic")],
            "2016": [u("bdg2", bdg_id, "2016", "optimistic"), u("bdg2", bdg_id, "2016", "pessimistic")],
            "2017": [u("bdg2", bdg_id, "2017", "optimistic"), u("bdg2", bdg_id, "2017", "pessimistic")],
            "calm_only_2016": u("bdg2", bdg_id, "2016", "pessimistic_calm_only"),
            "calm_only_2017": u("bdg2", bdg_id, "2017", "pessimistic_calm_only"),
            "calm_hot_share": {
                "tmy3": round(float(r[(r.source == "tmy3") & (r.site_id == tmy_id)].calm_hot_share.iloc[0]), 4),
                "2016": round(float(r[(r.source == "bdg2") & (r.site_id == bdg_id) & (r.year == "2016")].calm_hot_share.iloc[0]), 4),
                "2017": round(float(r[(r.source == "bdg2") & (r.site_id == bdg_id) & (r.year == "2017")].calm_hot_share.iloc[0]), 4),
            },
        }
    b = r[r.source == "bdg2"]
    n = r[(r.source == "nsrdb")]
    n10 = n[n.wind_height == "10m_loglaw"].set_index("site_id")
    n2 = n[n.wind_height == "2m_raw"].set_index("site_id")
    pess = b[b.bracket == "pessimistic"].set_index(["site_id", "year"])
    clear = b[b.bracket == "pessimistic_clear_sky"].set_index(["site_id", "year"])
    return {
        "case": "Drake 75 C, emissivity = absorptivity = 0.5, 4 azimuths pooled, static 40 C / 0.61 m/s perpendicular / 1000 W/m2",
        "same_metro_pairs": pairs,
        "bdg2_unsafe_optimistic_max": round(float(b[b.bracket == "optimistic"].unsafe_share.max()), 4),
        "bdg2_unsafe_pessimistic_max": round(float(pess.unsafe_share.max()), 4),
        "bdg2_worst_site_year": "/".join(map(str, pess.unsafe_share.idxmax())),
        "bdg2_clear_sky_uplift_max": round(float((clear.unsafe_share - pess.unsafe_share).max()), 4),
        "nsrdb_10m": {k: round(float(v), 4) for k, v in n10.unsafe_share.items()},
        "nsrdb_2m": {k: round(float(v), 4) for k, v in n2.unsafe_share.items()},
        "var_share_wind_min_all_actual_year": round(float(r[r.source != "tmy3"].var_share_wind.min()), 4),
        "var_share_ambient_max_all_actual_year": round(float(r[r.source != "tmy3"].var_share_ambient.max()), 4),
    }


if __name__ == "__main__":
    res = rows()
    (ROOT / "results").mkdir(exist_ok=True)
    res.to_csv(ROOT / "results" / "actual_year_by_case.csv", index=False, float_format="%.6f")
    h = headline(res)
    (ROOT / "results" / "actual_year_headline.json").write_text(json.dumps(h, indent=2) + "\n")
    print(json.dumps(h, indent=2))
