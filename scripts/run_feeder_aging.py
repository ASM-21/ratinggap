"""Track 2b: transformer aging under OCHRE-simulated homes, per unit of annual peak.

Reads data/ochre/feeder_loads.npz (six homes per group, 15-minute kW and kVAR) and each climate's
TMY3 air temperature. For every scenario x climate group:
  p_star      annual peak (x nameplate) at which yearly insulation aging equals normal life
  at_120      aging and its seasonal split when the transformer is sized for a 120% annual peak
  shape       peak month, load factor, longest run at or above 80% of peak, diversity factor
  variants    p_star under the transformer-parameter variants used in session 3
  iec         Alliander's IEC 60076-7 model on the same load and ambient at the p_star sizing

Outputs results/feeder_aging.json and results/feeder_aging_by_group.csv
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd

from ratinggap import feeder_aging as fa
from ratinggap import transformer as tx

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ("gas_ac", "heat_pump", "heat_pump_ev")
CLIMATES = ("duluth", "denver", "oklahoma_city", "houston", "phoenix", "san_francisco")
VARIANTS = {
    "split_50_30": dict(top_oil_rise_rated_k=50.0, hot_spot_gradient_rated_k=30.0),
    "split_60_20": dict(top_oil_rise_rated_k=60.0, hot_spot_gradient_rated_k=20.0),
    "R_3": dict(loss_ratio_r=3.0), "R_8": dict(loss_ratio_r=8.0),
    "tau_oil_120": dict(tau_oil_min=120.0), "tau_oil_240": dict(tau_oil_min=240.0),
}
SCREEN_PEAK = 1.2


def iec_aging(load_pu: np.ndarray, ambient_c: np.ndarray) -> float:
    logging.disable(logging.CRITICAL)
    from transformer_thermal_model.model import Model
    from transformer_thermal_model.schemas import InputProfile, UserTransformerSpecifications
    from transformer_thermal_model.transformer import DistributionTransformer
    s = tx.DISTRIBUTION_65C
    us = UserTransformerSpecifications(
        load_loss=s.loss_ratio_r * 1000, no_load_loss=1000, nom_load_sec_side=100.0, amb_temp_surcharge=0,
        top_oil_temp_rise=s.top_oil_rise_rated_k, winding_oil_gradient=s.hot_spot_gradient_rated_k, hot_spot_fac=1.0,
        time_const_oil=s.tau_oil_min, time_const_windings=s.tau_winding_min, oil_exp_x=s.n, winding_exp_y=2 * s.m)
    idx = pd.date_range("2018-01-01", periods=len(load_pu), freq="15min")
    prof = InputProfile.create(datetime_index=idx, load_profile=pd.Series(load_pu * 100.0, index=idx),
                               ambient_temperature_profile=pd.Series(ambient_c, index=idx))
    hs = Model(temperature_profile=prof, transformer=DistributionTransformer(user_specs=us)).run().hot_spot_temp_profile
    return float(tx.aging_factor(hs.to_numpy()).mean())


def main():
    homes = pd.read_csv(ROOT / "data" / "ochre" / "homes.csv")
    amb = {c: fa.ambient_15min(c) for c in CLIMATES}
    rows = []
    for sc in SCENARIOS:
        for cl in CLIMATES:
            g = fa.load_group(sc, cl)
            kva = fa.kva(g)
            a = amb[cl]
            p_star = fa.equal_life_peak(kva, a)
            at = fa.aging(kva, a, SCREEN_PEAK)
            at_star = fa.aging(kva, a, p_star)
            h = homes[(homes.scenario == sc) & (homes.climate == cl)]
            var = {k: fa.equal_life_peak(kva, a, tx.with_(tx.DISTRIBUTION_65C, **kw)) for k, kw in VARIANTS.items()}
            iec = iec_aging(kva / (kva.max() / p_star), a)
            peak_idx = int(np.argmax(kva))
            rows.append({
                "scenario": sc, "climate": cl, "p_star": round(p_star, 3),
                "p_star_variant_min": round(min(var.values()), 3), "p_star_variant_max": round(max(var.values()), 3),
                "aging_at_120": float(f"{at['annual_equivalent_aging']:.4g}"),
                "aging_share_winter_at_120": round(at["share_winter"], 3), "aging_share_summer_at_120": round(at["share_summer"], 3),
                "max_hot_spot_at_p_star_c": round(at_star["max_hot_spot_c"], 1),
                "iec_aging_at_p_star": round(iec, 3),
                "peak_kva_per_home": round(float(kva.max()) / len(h), 2),
                "peak_month": fa.peak_month(kva), "peak_ambient_c": round(float(a[peak_idx]), 1),
                "load_factor": round(fa.load_factor(kva), 3),
                "longest_run_above_80pct_h": fa.peak_duration_hours(kva),
                "diversity_factor": round(float(h.peak_kw.sum() / g["total_kw"].max()), 3),
                "annual_kwh_per_home": round(float(h.annual_kwh.mean())),
                "unmet_heat_c_hours_max": float(h.unmet_heat_c_hours.max()),
                "unmet_cool_c_hours_max": float(h.unmet_cool_c_hours.max()),
                "heat_share_of_peak": round(float(g["heat_kw"][peak_idx] / g["total_kw"][peak_idx]), 3),
                "cool_share_of_peak": round(float(g["cool_kw"][peak_idx] / g["total_kw"][peak_idx]), 3),
                "ev_share_of_peak": round(float(g["ev_kw"][peak_idx] / g["total_kw"][peak_idx]), 3),
            })
            print(sc, cl, rows[-1]["p_star"], flush=True)
    d = pd.DataFrame(rows)
    # nameplate a utility would need per home for the group to age at the normal rate
    d["kva_per_home_normal_life"] = (d.peak_kva_per_home / d.p_star).round(3)
    d.to_csv(ROOT / "results" / "feeder_aging_by_group.csv", index=False)
    rows = d.to_dict("records")
    wide = d.pivot(index="climate", columns="scenario", values="p_star")
    winter_peaking = d[d.peak_month.isin([12, 1, 2])]
    summer_peaking = d[d.peak_month.isin([6, 7, 8, 9])]
    def step(a: str, b: str) -> dict:
        """Change from scenario a to b, per climate: annual peak versus the nameplate needed for normal life."""
        x, y = d[d.scenario == a].set_index("climate"), d[d.scenario == b].set_index("climate")
        return {c: {"peak_ratio": round(float(y.loc[c, "peak_kva_per_home"] / x.loc[c, "peak_kva_per_home"]), 3),
                    "needed_ratio": round(float(y.loc[c, "kva_per_home_normal_life"] / x.loc[c, "kva_per_home_normal_life"]), 3)}
                for c in CLIMATES}

    head = {
        "design": "six OCHRE homes per group (one ResStock house, schedules shifted by weeks, setpoints varied); "
                  "transformer sized so the annual 15-minute kVA peak is p x nameplate; IEEE Clause 7 model, TMY3 ambient",
        "p_star_range": [float(d.p_star.min()), float(d.p_star.max())],
        "p_star_min_group": d.loc[d.p_star.idxmin(), ["scenario", "climate"]].tolist(),
        "p_star_max_group": d.loc[d.p_star.idxmax(), ["scenario", "climate"]].tolist(),
        "p_star_by_scenario": {s: [float(d[d.scenario == s].p_star.min()), float(d[d.scenario == s].p_star.max())] for s in SCENARIOS},
        "p_star_change_gas_to_heat_pump": {c: round(float(wide.loc[c, "heat_pump"] - wide.loc[c, "gas_ac"]), 3) for c in wide.index},
        "winter_peaking_groups": int(len(winter_peaking)), "summer_peaking_groups": int(len(summer_peaking)),
        "p_star_winter_peaking": [float(winter_peaking.p_star.min()), float(winter_peaking.p_star.max())] if len(winter_peaking) else None,
        "p_star_summer_peaking": [float(summer_peaking.p_star.min()), float(summer_peaking.p_star.max())] if len(summer_peaking) else None,
        "aging_at_120_range": [float(d.aging_at_120.min()), float(d.aging_at_120.max())],
        "aging_at_120_ratio_max_over_min": float(f"{d.aging_at_120.max() / d.aging_at_120.min():.3g}"),
        "p_star_variant_span": [float(d.p_star_variant_min.min()), float(d.p_star_variant_max.max())],
        "iec_aging_at_p_star_range": [float(d.iec_aging_at_p_star.min()), float(d.iec_aging_at_p_star.max())],
        "diversity_factor_range": [float(d.diversity_factor.min()), float(d.diversity_factor.max())],
        "unmet_c_hours_max": round(float(max(d.unmet_heat_c_hours_max.max(), d.unmet_cool_c_hours_max.max())), 1),
        "sizing_rounds_max": int(homes.sizing_rounds.max()) if "sizing_rounds" in homes else 1,
        "load_factor_range": [float(d.load_factor.min()), float(d.load_factor.max())],
        "longest_run_above_80pct_h_range": [float(d.longest_run_above_80pct_h.min()), float(d.longest_run_above_80pct_h.max())],
        "gas_to_heat_pump": step("gas_ac", "heat_pump"),
        "heat_pump_to_heat_pump_ev": step("heat_pump", "heat_pump_ev"),
        "groups": rows,
    }
    (ROOT / "results" / "feeder_aging.json").write_text(json.dumps(head, indent=2) + "\n")
    print(json.dumps({k: v for k, v in head.items() if k != "groups"}, indent=2))
    print(d[["scenario", "climate", "p_star", "aging_at_120", "peak_month", "peak_ambient_c", "longest_run_above_80pct_h",
             "load_factor", "peak_kva_per_home", "diversity_factor", "heat_share_of_peak", "cool_share_of_peak",
             "ev_share_of_peak", "iec_aging_at_p_star"]].to_string())


if __name__ == "__main__":
    main()
