"""Track 4: Order 881 AAR capture and risk on every weather source.

Outputs results/aar_by_case.csv and results/aar_headline.json.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ratinggap import aar, weather
from ratinggap import static_error as se
from ratinggap.assets import DRAKE

ROOT = Path(__file__).resolve().parents[1]
TMAX_C = 75.0
BRACKETS = {"pessimistic": dict(calm_ms=se.CALM_LOW_MS, unknown_dir="parallel"),
            "optimistic": dict(calm_ms=se.CALM_HIGH_MS, unknown_dir="perpendicular")}


def run_one(meta, df, **kw) -> dict:
    case = se.Case(DRAKE, 0.5, 0.5, TMAX_C, **kw)
    lines = pd.concat([aar.evaluate(meta, df, case, az) for az in se.AZIMUTHS_DEG])
    return aar.summarize(lines)


def rows():
    out = []
    for site in weather.load_manifest():
        meta, df = weather.load_site(site)
        for b, kw in BRACKETS.items():
            out.append({"source": "tmy3", "site_id": site.site_id, "year": "TMY3", "climate": site.climate,
                        "bracket": b, **run_one(meta, df, **kw)})
    for sid in weather.bdg2_sites().site_id:
        for year in (2016, 2017):
            meta, df = weather.load_bdg2(sid, year)
            for b, kw in BRACKETS.items():
                out.append({"source": "bdg2", "site_id": sid, "year": str(year), "climate": meta["climate"],
                            "bracket": b, **run_one(meta, df, **kw)})
    for sid in weather.nsrdb_sites().site_id:
        meta, df = weather.load_nsrdb(sid, to_height_m=weather.CONDUCTOR_HEIGHT_M)
        out.append({"source": "nsrdb", "site_id": sid, "year": "2017", "climate": meta["climate"],
                    "bracket": "point", **run_one(meta, df, **BRACKETS["optimistic"])})
        print(sid, flush=True)
    return pd.DataFrame(out)


DIR_UNKNOWN_FLAG = 0.10  # station-years with more than this share of wind-without-direction hours


def flagged_station_years() -> dict[str, float]:
    """Station-years whose pessimistic bracket is dominated by missing directions (set after seeing Austin)."""
    out = {}
    for sid in weather.bdg2_sites().site_id:
        for year in (2016, 2017):
            share = float(weather.load_bdg2(sid, year)[1].dir_unknown.mean())
            if share > DIR_UNKNOWN_FLAG:
                out[f"{sid}_{year}"] = round(share, 4)
    return out


def _rng(s: pd.Series) -> list[float]:
    return [round(float(s.min()), 4), round(float(s.max()), 4)]


def headline(r: pd.DataFrame) -> dict:
    flags = flagged_station_years()
    key = r.site_id + "_" + r.year.astype(str)
    clean = r[~key.isin(flags)]
    pess = clean[clean.bracket.isin(["pessimistic", "point"])]
    opt = clean[clean.bracket.isin(["optimistic", "point"])]
    ratio = (pess.aar_unsafe_share / pess.static_unsafe_share.where(pess.static_unsafe_share > 0)).dropna()
    nsr = r[r.source == "nsrdb"]
    by_src = {}
    for src in ("tmy3", "bdg2", "nsrdb"):
        p_ = pess[pess.source == src]
        o_ = opt[opt.source == src]
        by_src[src] = {"aar_unsafe_pessimistic": _rng(p_.aar_unsafe_share), "aar_unsafe_optimistic": _rng(o_.aar_unsafe_share),
                       "static_unsafe_pessimistic": _rng(p_.static_unsafe_share)}
    fl = r[key.isin(flags) & (r.bracket == "pessimistic")]
    return {
        "case": "Drake 75 C, emissivity = absorptivity = 0.5, 4 azimuths pooled; AAR = hourly ambient (perfect "
                "forecast), 0.61 m/s perpendicular, 1000 W/m2 by day and 0 at night",
        "n_cases": int(len(r)),
        "flag_rule": f"station-years with more than {DIR_UNKNOWN_FLAG:.0%} of hours reporting wind without a direction "
                     "are reported separately (rule set after seeing the result)",
        "flagged": flags,
        "flagged_aar_unsafe_pessimistic": {f"{a}_{b}": round(float(v), 4)
                                           for a, b, v in zip(fl.site_id, fl.year, fl.aar_unsafe_share)},
        "nominal_capture_range": _rng(clean.nominal_capture),
        "safe_capture_range": _rng(clean.safe_capture),
        "mean_aar_uplift_range": _rng(clean.mean_aar_uplift),
        "mean_dlr_uplift_range": _rng(clean.mean_dlr_uplift),
        "aar_unsafe_pessimistic_range": _rng(pess.aar_unsafe_share),
        "aar_unsafe_optimistic_range": _rng(opt.aar_unsafe_share),
        "by_source": by_src,
        "aar_over_static_unsafe_ratio_median_pessimistic": round(float(ratio.median()), 2),
        "aar_over_static_unsafe_ratio_range_pessimistic": [round(float(ratio.min()), 2), round(float(ratio.max()), 2)],
        "night_share_of_aar_unsafe_median": round(float(clean.night_share_of_aar_unsafe.median()), 4),
        "night_share_of_aar_unsafe_range": _rng(clean.night_share_of_aar_unsafe),
        "night_share_of_hours_median": round(float(clean.night_share_of_hours.median()), 4),
        "calm_share_of_aar_unsafe_pessimistic_range": _rng(pess[pess.source != "nsrdb"].calm_share_of_aar_unsafe),
        "median_overrating_when_unsafe_pessimistic_range": _rng(pess.median_overrating_when_unsafe),
        "nsrdb_aar_unsafe": {k: round(float(v), 4) for k, v in nsr.set_index("site_id").aar_unsafe_share.items()},
        "nsrdb_night_share": {k: round(float(v), 4) for k, v in nsr.set_index("site_id").night_share_of_aar_unsafe.items()},
    }


if __name__ == "__main__":
    import sys
    if "--headline-only" in sys.argv:
        res = pd.read_csv(ROOT / "results" / "aar_by_case.csv", dtype={"year": str})
    else:
        res = rows()
        res.to_csv(ROOT / "results" / "aar_by_case.csv", index=False, float_format="%.6f")
    h = headline(res)
    (ROOT / "results" / "aar_headline.json").write_text(json.dumps(h, indent=2) + "\n")
    print(json.dumps(h, indent=2))
    cols = ["source", "site_id", "year", "bracket", "nominal_capture", "safe_capture", "static_unsafe_share",
            "aar_unsafe_share", "night_share_of_aar_unsafe", "median_overrating_when_unsafe"]
    print(res[cols].round(4).to_string())
