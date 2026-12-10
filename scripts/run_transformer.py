"""Track 2: seasonal aging per unit of peak, peak duration, and model cross-checks.

Outputs results/transformer_grid.csv and results/transformer_headline.json.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd

from ratinggap import transformer as tx
from ratinggap import transformer_experiment as te

ROOT = Path(__file__).resolve().parents[1]
SITES = ("phoenix", "houston", "denver", "duluth", "helena", "san_francisco")
PEAKS = (1.0, 1.2, 1.4, 1.6)
HOURS = (2, 4, 8, 12)
VARIANTS = {
    "base": {},
    "split_50_30": dict(top_oil_rise_rated_k=50.0, hot_spot_gradient_rated_k=30.0),
    "split_60_20": dict(top_oil_rise_rated_k=60.0, hot_spot_gradient_rated_k=20.0),
    "R_3": dict(loss_ratio_r=3.0),
    "R_8": dict(loss_ratio_r=8.0),
    "tau_oil_120": dict(tau_oil_min=120.0),
    "tau_oil_240": dict(tau_oil_min=240.0),
}


def iec_hot_spot(load, amb):
    logging.disable(logging.CRITICAL)
    from transformer_thermal_model.model import Model
    from transformer_thermal_model.schemas import InputProfile, UserTransformerSpecifications
    from transformer_thermal_model.transformer import DistributionTransformer
    s = tx.DISTRIBUTION_65C
    us = UserTransformerSpecifications(
        load_loss=s.loss_ratio_r * 1000, no_load_loss=1000, nom_load_sec_side=100.0, amb_temp_surcharge=0,
        top_oil_temp_rise=s.top_oil_rise_rated_k, winding_oil_gradient=s.hot_spot_gradient_rated_k, hot_spot_fac=1.0,
        time_const_oil=s.tau_oil_min, time_const_windings=s.tau_winding_min, oil_exp_x=s.n, winding_exp_y=2 * s.m)
    idx = pd.date_range("2021-01-01", periods=len(load), freq=f"{int(te.STEP_MIN)}min")
    prof = InputProfile.create(datetime_index=idx, load_profile=pd.Series(load * 100.0, index=idx),
                               ambient_temperature_profile=pd.Series(amb, index=idx))
    return Model(temperature_profile=prof, transformer=DistributionTransformer(user_specs=us)).run().hot_spot_temp_profile.to_numpy()


def main():
    days = {(s, k): te.design_day(s, k) for s in SITES for k in ("hot", "cold")}
    rows = []
    for var, kw in VARIANTS.items():
        spec = tx.with_(tx.DISTRIBUTION_65C, **kw)
        for s in SITES:
            for P in PEAKS:
                for H in HOURS:
                    hot = te.run_day(spec, days[(s, "hot")], P, H)
                    cold = te.run_day(spec, days[(s, "cold")], P, H)
                    rows.append({"variant": var, "site_id": s, "peak_pu": P, "hours": H,
                                 "hot_week_mean_c": float(days[(s, "hot")].mean()),
                                 "cold_week_mean_c": float(days[(s, "cold")].mean()),
                                 "aging_hot": hot["equivalent_aging"], "aging_cold": cold["equivalent_aging"],
                                 "max_hs_hot": hot["max_hot_spot_c"], "max_hs_cold": cold["max_hot_spot_c"]})
    g = pd.DataFrame(rows)
    g["season_ratio"] = g.aging_hot / g.aging_cold
    g.to_csv(ROOT / "results" / "transformer_grid.csv", index=False, float_format="%.6g")

    base = g[g.variant == "base"].set_index(["site_id", "peak_pu", "hours"])
    spec = tx.DISTRIBUTION_65C
    eq_peak = {s: round(te.winter_equal_aging_peak(spec, days[(s, "cold")], days[(s, "hot")]), 3) for s in SITES}
    ratio_2 = {s: round(float(base.loc[(s, 1.2, 2), "season_ratio"]), 1) for s in SITES}
    ratio_12 = {s: round(float(base.loc[(s, 1.2, 12), "season_ratio"]), 1) for s in SITES}
    dur_cold = {s: round(float(base.loc[(s, 1.2, 12), "aging_cold"] / base.loc[(s, 1.2, 2), "aging_cold"]), 1) for s in SITES}
    dur_hot = {s: round(float(base.loc[(s, 1.2, 12), "aging_hot"] / base.loc[(s, 1.2, 2), "aging_hot"]), 1) for s in SITES}
    sens = g[(g.peak_pu == 1.2) & (g.hours == 2)].groupby("site_id").season_ratio.agg(["min", "max"])

    # IEC cross-check on the base grid corners
    diffs, ratios, point = [], [], []
    for s in ("phoenix", "duluth", "houston"):
        for k in ("hot", "cold"):
            for P, H in ((1.2, 2), (1.2, 12), (1.6, 4)):
                load = np.tile(te.day_profile(P, H), te.SPINUP_DAYS)
                amb = np.tile(np.repeat(days[(s, k)], int(60 / te.STEP_MIN)), te.SPINUP_DAYS)
                last = int(24 * 60 / te.STEP_MIN)
                ours = tx.simulate(spec, load, amb, te.STEP_MIN).hot_spot_c.to_numpy()[-last:]
                iec = iec_hot_spot(load, amb)[-last:]
                diffs.append(abs(ours.max() - iec.max()))
                point.append(float(np.abs(ours - iec).max()))
                ratios.append(tx.aging_factor(iec).mean() / tx.aging_factor(ours).mean())
    h = {
        "design": f"0.5 pu base, one daily peak from {te.START_HOUR}:00, hottest vs coldest 7-day mean diurnal ambient "
                  f"at the same TMY3 site, 5-day spin-up, {te.STEP_MIN:.0f}-minute steps",
        "season_ratio_120pct_2h": ratio_2,
        "season_ratio_120pct_12h": ratio_12,
        "winter_peak_equal_to_summer_120pct_2h": eq_peak,
        "cold_aging_multiplier_2h_to_12h_at_120pct": dur_cold,
        "hot_aging_multiplier_2h_to_12h_at_120pct": dur_hot,
        "season_ratio_120pct_2h_across_variants": {s: [round(float(a), 1), round(float(b), 1)] for s, (a, b) in sens.iterrows()},
        "iec_cross_check_max_peak_hot_spot_diff_c": round(float(max(diffs)), 2),
        "iec_cross_check_max_pointwise_diff_c": round(float(max(point)), 2),
        "iec_cross_check_aging_ratio_range": [round(float(min(ratios)), 3), round(float(max(ratios)), 3)],
    }
    (ROOT / "results" / "transformer_headline.json").write_text(json.dumps(h, indent=2) + "\n")
    print(json.dumps(h, indent=2))


if __name__ == "__main__":
    main()
