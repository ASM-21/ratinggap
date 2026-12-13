"""Cross-track test, stated in the scoping doc before any track was built:

  Every rating here is written against air temperature but fails on a second variable it
  ignores. The hypothesis survives if temperature explains under half the rating error in all
  three asset classes.

Inputs are the tracks' own results files; nothing is re-fitted here.
  conductors   Shapley covariance share of ln(hourly/static rating) carried by ambient
               temperature (results/headline.json, results/actual_year_headline.json)
  transformers balanced 2 x 2 design per site at a 120% peak: hottest vs coldest week, 2-hour
               vs 12-hour peak; Shapley share of ln(daily aging) variance carried by the week
               (ambient), interaction split equally (results/transformer_grid.csv). The share
               depends on the design ranges, which are stated.
  generators   R-squared of the reported winter/summer capacity ratio on the thermodynamic
               prediction, which varies only with site temperature (results/generation_headline.json)

Writes results/cross_track.json
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results"
THERMAL = ("gas_turbine", "oil_turbine", "combined_cycle", "fossil_steam", "nuclear")


def transformer_shares() -> dict[str, float]:
    g = pd.read_csv(RES / "transformer_grid.csv")
    g = g[(g.variant == "base") & (g.peak_pu == 1.2) & (g.hours.isin([2, 12]))]
    out = {}
    for site, d in g.groupby("site_id"):
        a = {(s, h): np.log(float(d[d.hours == h][f"aging_{s}"].iloc[0])) for s in ("hot", "cold") for h in (2, 12)}
        grand = np.mean(list(a.values()))
        se = {s: np.mean([a[(s, h)] for h in (2, 12)]) - grand for s in ("hot", "cold")}
        de = {h: np.mean([a[(s, h)] for s in ("hot", "cold")]) - grand for h in (2, 12)}
        ss_s = 2 * sum(v ** 2 for v in se.values())
        ss_d = 2 * sum(v ** 2 for v in de.values())
        ss_t = sum((v - grand) ** 2 for v in a.values())
        ss_i = ss_t - ss_s - ss_d
        out[site] = round(float((ss_s + ss_i / 2) / ss_t), 3)
    return out


def main():
    h1 = json.loads((RES / "headline.json").read_text())
    h2 = json.loads((RES / "actual_year_headline.json").read_text())
    gen = json.loads((RES / "generation_headline.json").read_text())["groups"]
    tx = transformer_shares()
    cond_max = max(h1["var_share_ambient_max_all_drake_cases"], h2["var_share_ambient_max_all_actual_year"])
    gen_r2 = {k: gen[k]["unit_r2_temperature_only"] for k in THERMAL}
    out = {
        "hypothesis": "temperature explains under half the rating error in all three asset classes",
        "conductors_ambient_share_max": round(cond_max, 3),
        "conductors_second_variable": "wind",
        "transformers_ambient_share_by_site": tx,
        "transformers_design": "120% peak on 0.5 pu base; hottest vs coldest 7-day mean diurnal week; 2 h vs 12 h peak",
        "transformers_second_variable": "peak duration (through the oil time constant)",
        "generators_temperature_r2_by_group": gen_r2,
        "generators_second_variable": "reporting (identical summer and winter values) and the generator nameplate",
        "verdict_by_asset": {
            "conductors": cond_max < 0.5,
            "transformers": all(v < 0.5 for v in tx.values()),
            "generators": all(v < 0.5 for v in gen_r2.values()),
        },
    }
    out["verdict"] = "survives" if all(out["verdict_by_asset"].values()) else "fails"
    # Re-test added after the verdict, on measured loads (session 6). It does not change the pre-stated verdict above.
    ba_path = RES / "building_aging.json"
    if ba_path.exists():
        b = json.loads(ba_path.read_text())
        out["transformers_measured_retest"] = {
            "what": "share of explained variance in log p_star across measured building-years carried by air temperature "
                    "in the top 10% of load hours, against load shape (Shapley split)",
            "ambient_share": b["ambient_share_of_explained_variance"], "n_building_years": b["n_building_years"],
            "below_half": b["ambient_share_of_explained_variance"] < 0.5,
        }
    # Second re-test (session 8): the same split once temperature limits can bind as well as aging.
    lim_path = RES / "limits.json"
    if lim_path.exists():
        lm = json.loads(lim_path.read_text())["ambient_share_of_explained_variance"]
        out["transformers_measured_retest_temperature_limits"] = {
            "what": "as transformers_measured_retest, for the binding peak (lowest of the aging peak and the top-oil and "
                    "hot-spot limit peaks) under each limit set in results/limits.json",
            "ambient_share": {k: v for k, v in lm.items() if k != "aging_only"},
            "below_half": all(v < 0.5 for k, v in lm.items() if k != "aging_only"),
        }
    (RES / "cross_track.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
