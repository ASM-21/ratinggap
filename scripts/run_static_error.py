"""Run the static-error slice on every manifest site and write results/.

Outputs
  results/static_error_by_case.csv  one row per site x conductor x surface x calm treatment
  results/headline.json             the numbers the README and FINDINGS quote
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ratinggap import static_error as se
from ratinggap import weather
from ratinggap.assets import CONDUCTORS

ROOT = Path(__file__).resolve().parents[1]
TMAX_C = 75.0
SURFACES = {"eps_alpha_0.5": (0.5, 0.5), "eps_alpha_0.8": (0.8, 0.8)}
CALMS = {"calm_0": se.CALM_LOW_MS, "calm_1.03": se.CALM_HIGH_MS}


def run() -> pd.DataFrame:
    rows = []
    for site in weather.load_manifest():
        meta, df = weather.load_site(site)
        calm_share = float(df.calm.mean())
        for cname, spec in CONDUCTORS.items():
            for sname, (eps, alpha) in SURFACES.items():
                for kname, calm_ms in CALMS.items():
                    case = se.Case(spec, eps, alpha, TMAX_C, calm_ms)
                    lines = pd.concat([se.evaluate(meta, df, case, az) for az in se.AZIMUTHS_DEG])
                    s = se.summarize(lines)
                    rows.append({"site_id": site.site_id, "climate": site.climate, "conductor": cname,
                                 "surface": sname, "calm_treatment": kname, "reported_calm_share": calm_share, **s})
                    print(site.site_id, cname, sname, kname, f"unsafe={s['unsafe_share']:.4f}", flush=True)
    return pd.DataFrame(rows)


def headline(res: pd.DataFrame) -> dict:
    base = res[(res.conductor == "drake") & (res.surface == "eps_alpha_0.5")]
    lo = base[base.calm_treatment == "calm_1.03"].set_index("site_id")
    hi = base[base.calm_treatment == "calm_0"].set_index("site_id")
    sites = {}
    for sid in hi.index:
        sites[sid] = {
            "climate": hi.loc[sid, "climate"],
            "unsafe_share_low": round(float(lo.loc[sid, "unsafe_share"]), 4),
            "unsafe_share_high": round(float(hi.loc[sid, "unsafe_share"]), 4),
            "median_headroom_safe_high": round(float(hi.loc[sid, "median_headroom_safe"]), 4),
            "mean_deficit_unsafe_high": round(float(hi.loc[sid, "mean_deficit_unsafe"]), 4),
            "var_share_wind_high": round(float(hi.loc[sid, "var_share_wind"]), 4),
            "var_share_ambient_high": round(float(hi.loc[sid, "var_share_ambient"]), 4),
            "night_share_of_unsafe_high": round(float(hi.loc[sid, "night_share_of_unsafe"]), 4),
            "reported_calm_share": round(float(hi.loc[sid, "reported_calm_share"]), 4),
        }
    allv = res[res.conductor == "drake"]
    return {
        "case": "Drake 795 kcmil ACSR, 75 C max, static 40 C / 0.61 m/s perpendicular / 1000 W/m2, "
                "emissivity = absorptivity = 0.5, 4 line azimuths pooled, TMY3",
        "sites": sites,
        "unsafe_share_low_min": round(float(lo.unsafe_share.min()), 4),
        "unsafe_share_high_max": round(float(hi.unsafe_share.max()), 4),
        "var_share_wind_min_all_drake_cases": round(float(allv.var_share_wind.min()), 4),
        "var_share_ambient_max_all_drake_cases": round(float(allv.var_share_ambient.max()), 4),
    }


if __name__ == "__main__":
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    res = run()
    res.to_csv(out / "static_error_by_case.csv", index=False, float_format="%.6f")
    h = headline(res)
    (out / "headline.json").write_text(json.dumps(h, indent=2) + "\n")
    print(json.dumps(h, indent=2))
