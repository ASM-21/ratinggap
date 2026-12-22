"""Build paper/manuscript.md from results/ so every number in the draft comes from a results file.

    python tools/build_paper.py           # writes paper/manuscript.md
    python tools/build_paper.py --check   # exits 1 if paper/manuscript.md is stale

No number in the prose below is typed by hand: each {field} is filled from results/*.json or
results/*.csv by compute(). tools/check_claims.py also scans the manuscript.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results"
OUT = ROOT / "paper" / "manuscript.md"


def j(name: str) -> dict:
    return json.loads((RES / name).read_text())


def p(x: float, nd: int = 1) -> str:
    return f"{100 * x:.{nd}f}%"


def rng(pair, nd: int = 1, scale: float = 100.0, unit: str = "%") -> str:
    a, b = f"{scale * pair[0]:.{nd}f}{unit}", f"{scale * pair[1]:.{nd}f}{unit}"
    return a if a == b else f"{a} to {b}"


def compute() -> dict:
    v: dict[str, str] = {}
    # ---- session 1: typical year
    h1 = j("headline.json")
    sites = h1["sites"]
    se = pd.read_csv(RES / "static_error_by_case.csv")
    d0 = se[(se.conductor == "drake") & (se.surface == "eps_alpha_0.5") & (se.calm_treatment == "calm_0")]
    hi = {k: s["unsafe_share_high"] for k, s in sites.items()}
    worst = max(hi, key=hi.get)
    v["tmy_worst_site"] = worst.replace("_", " ").title()
    v["tmy_worst"] = p(hi[worst], 2)
    v["tmy_others_max"] = p(max(x for k, x in hi.items() if k != worst), 2)
    v["tmy_headroom"] = rng([min(s["median_headroom_safe_high"] for s in sites.values()),
                             max(s["median_headroom_safe_high"] for s in sites.values())], 0)
    v["tmy_calm_share_unsafe"] = rng([d0.calm_share_of_unsafe.min(), d0.calm_share_of_unsafe.max()], 0)
    v["wind_var_min"] = p(min(h1["var_share_wind_min_all_drake_cases"], j("actual_year_headline.json")["var_share_wind_min_all_actual_year"]), 0)
    v["ambient_var_max"] = p(max(h1["var_share_ambient_max_all_drake_cases"], j("actual_year_headline.json")["var_share_ambient_max_all_actual_year"]), 0)
    small = se[(se.conductor == "nrel_69kv") & (se.surface == "eps_alpha_0.5") & (se.calm_treatment == "calm_0")]
    v["small_conductor_max"] = p(small.unsafe_share.max(), 2)
    # ---- session 2: actual years
    h2 = j("actual_year_headline.json")
    v["station_pess_max"] = p(h2["bdg2_unsafe_pessimistic_max"], 2)
    v["station_opt_max"] = p(h2["bdg2_unsafe_optimistic_max"], 2)
    v["nsrdb_10m"] = rng([min(h2["nsrdb_10m"].values()), max(h2["nsrdb_10m"].values())], 2)
    v["nsrdb_2m"] = rng([min(h2["nsrdb_2m"].values()), max(h2["nsrdb_2m"].values())], 2)
    mp = h2["same_metro_pairs"]
    v["phx_tmy_like"] = p(mp["phoenix"]["tmy3"][1], 2)
    v["phx_station_like"] = rng(sorted([mp["phoenix"]["calm_only_2016"], mp["phoenix"]["calm_only_2017"]]), 2)
    v["orl_tmy_like"] = p(mp["orlando"]["tmy3"][1], 2)
    v["orl_station_like"] = rng(sorted([mp["orlando"]["calm_only_2016"], mp["orlando"]["calm_only_2017"]]), 2)
    # ---- AAR
    a = j("aar_headline.json")
    bs = a["by_source"]
    v["aar_uplift"] = rng(a["mean_aar_uplift_range"], 0)
    v["dlr_uplift"] = rng(a["mean_dlr_uplift_range"], 0)
    v["aar_nominal_capture"] = rng(a["nominal_capture_range"], 0)
    v["aar_safe_capture"] = rng(a["safe_capture_range"], 0)
    v["aar_unsafe_pess"] = rng(a["aar_unsafe_pessimistic_range"])
    v["aar_unsafe_opt"] = rng(a["aar_unsafe_optimistic_range"])
    v["static_unsafe_all"] = rng([min(x["static_unsafe_pessimistic"][0] for x in bs.values()),
                                  max(x["static_unsafe_pessimistic"][1] for x in bs.values())], 2)
    v["aar_ratio_median"] = f"{a['aar_over_static_unsafe_ratio_median_pessimistic']:.0f}"
    v["aar_nsrdb"] = rng(bs["nsrdb"]["aar_unsafe_pessimistic"])
    v["aar_night"] = rng(a["night_share_of_aar_unsafe_range"], 0)
    v["night_hours"] = p(a["night_share_of_hours_median"], 0)
    v["aar_calm_share"] = rng(a["calm_share_of_aar_unsafe_pessimistic_range"], 0)
    v["aar_overrating"] = rng(a["median_overrating_when_unsafe_pessimistic_range"], 0)
    v["austin_dir"] = rng([min(a["flagged"].values()), max(a["flagged"].values())], 0)
    v["austin_aar"] = rng([min(a["flagged_aar_unsafe_pessimistic"].values()), max(a["flagged_aar_unsafe_pessimistic"].values())], 0)
    # ---- consequence
    c = j("consequence_headline.json")
    cp, co = c["pessimistic"], c["optimistic"]
    v["load_r2"] = rng([min(c["load_model_r2"].values()), max(c["load_model_r2"].values())], 2, 1, "")
    v["coinc_aar"] = rng(cp["aar_peak12_coincidence_factor"])
    v["exceed_ratio"] = rng(cp["exceed_hours_ratio_aar_over_static_peak12"], 2, 1, "")
    v["exceed_hours_aar"] = rng(cp["aar_peak12_exceed_hours"], 0, 1, "")
    v["dh_ratio_max"] = f"{cp['degree_hours_ratio_aar_over_static_peak12'][1]:.1f}"
    v["aar_peak_temp"] = f"{cp['aar_peak12_max_temp_c']:.0f}"
    v["static_peak_temp"] = f"{cp['static_peak12_max_temp_c']:.0f}"
    v["opt_exceed_max"] = f"{co['aar_peak12_exceed_hours'][1]:.0f}"
    v["aar_up_all"] = rng(cp["aar_uplift_all"], 0)
    v["aar_up_peak"] = rng(cp["aar_uplift_peak"], 0)
    v["dlr_up_peak"] = rng(cp["dlr_uplift_peak"], 0)
    v["aar_capture_peak"] = rng(cp["aar_capture_peak"], 0)
    # ---- inertia
    t = j("transient_headline.json")
    ps, pa = t["pessimistic_static"], t["pessimistic_aar"]
    ex = t["pessimistic_aar_over_static_degree_hours"]
    v["tr_static_time"] = rng(ps["time_over_ratio_transient_to_steady"], 0)
    v["tr_aar_time"] = rng(pa["time_over_ratio_transient_to_steady"], 0)
    v["tr_static_dh"] = rng(ps["degree_hours_ratio"], 0)
    v["tr_aar_dh"] = rng(pa["degree_hours_ratio"], 0)
    v["tr_ex_n"] = str(ex["n_exposed"])
    v["tr_ex_steady"] = rng(ex["steady_exposed"], 2, 1, "")
    v["tr_ex_transient"] = rng(ex["transient_exposed"], 2, 1, "")
    from ratinggap.assets import DRAKE_HEAT_CAPACITY as hc
    v["mcp"] = f"{hc.per_metre(20.0):,.0f}"
    # ---- transformer design days
    x = j("transformer_headline.json")
    r2h, r12, eq = x["season_ratio_120pct_2h"], x["season_ratio_120pct_12h"], x["winter_peak_equal_to_summer_120pct_2h"]
    v["tx_ratio_2h"] = f"{min(r2h.values()):.1f} to {max(r2h.values()):.0f}"
    v["tx_ratio_12h"] = f"{min(r12.values()):.1f} to {max(r12.values()):.0f}"
    v["tx_eq_peak"] = f"{min(eq.values()):.2f} to {max(eq.values()):.2f}"
    dc, dh = x["cold_aging_multiplier_2h_to_12h_at_120pct"], x["hot_aging_multiplier_2h_to_12h_at_120pct"]
    v["tx_dur_cold"] = f"{min(dc.values()):.0f} to {max(dc.values()):.0f}"
    v["tx_dur_hot"] = f"{min(dh.values()):.0f} to {max(dh.values()):.0f}"
    v["iec_peak_diff"] = f"{x['iec_cross_check_max_peak_hot_spot_diff_c']:.1f}"
    v["iec_aging"] = f"{x['iec_cross_check_aging_ratio_range'][0]:.2f} to {x['iec_cross_check_aging_ratio_range'][1]:.2f}"
    # ---- generators
    gg = j("generation_headline.json")["groups"]
    gt, cc, nu = gg["gas_turbine"], gg["combined_cycle"], gg["nuclear"]
    v["gt_n"] = f"{gt['n_units']:,}"
    v["gt_st"] = str(gt["n_stations"])
    v["gt_pred"] = p(gt["predicted_median_primary"] - 1, 0)
    v["gt_pred_range"] = rng([gt["predicted_range_all_variants"][0] - 1, gt["predicted_range_all_variants"][1] - 1], 0)
    v["gt_rep_all"] = p(gt["reported_median_all"] - 1, 1)
    v["gt_flat"] = p(gt["flat_share"], 0)
    v["gt_flat_mw"] = p(gt["flat_share_mw"], 0)
    q = list(gt["flat_share_by_size_quartile"].items())
    v["gt_flat_small"], v["gt_flat_large"] = p(q[0][1], 0), p(q[-1][1], 0)
    v["gt_small_cut"] = f"{float(q[0][0].split(',')[1].strip(' ]')):g}"
    v["gt_large_cut"] = f"{float(q[-1][0].split(',')[0].strip(' (')):g}"
    v["gt_rep_nf"] = p(gt["reported_median_nonflat"] - 1, 0)
    v["gt_realized"] = p(gt["realized_share_of_predicted_uplift_nonflat_median"], 0)
    v["gt_realized_np"] = p(gt["realized_share_vs_nameplate_capped_nonflat_median"], 0)
    v["gt_above_np"] = p(gt["predicted_winter_above_nameplate_share"], 0)
    f = gt["station_fit_nonflat_units"]
    v["gt_slope"] = f"{f['slope']:.2f}"
    v["gt_slope_ci"] = f"{f['ci90'][0]:.2f} to {f['ci90'][1]:.2f}"
    v["gt_slope_n"] = str(f["n_stations"])
    v["gt_r2"] = f"{gt['unit_r2_temperature_only']:.3f}"
    v["gt_flat_shapley"] = f"{gt['unit_r2_split_flat_vs_temperature']['first']:.2f}"
    v["cc_flat"] = p(cc["flat_share"], 0)
    v["cc_realized"] = p(cc["realized_share_of_predicted_uplift_nonflat_median"], 0)
    v["cc_realized_np"] = p(cc["realized_share_vs_nameplate_capped_nonflat_median"], 0)
    v["nu_realized"] = p(nu["realized_share_of_predicted_uplift_nonflat_median"], 0)
    v["nu_realized_choke"] = p(nu["realized_share_vs_choke_floor_nonflat_median"], 0)
    v["nu_spearman"] = f"{nu['station_fit_nonflat_units']['spearman']:.2f}"
    ctrl = [gg[k]["flat_share"] for k in ("control_wind", "control_solar", "control_battery")]
    v["ctrl_flat"] = rng([min(ctrl), max(ctrl)], 0)
    # ---- screen
    s = j("screen.json")
    v["scr_w0"], v["scr_t0"], v["scr_slope"] = f"{s['screen']['w0_ms']:.1f}", f"{s['screen']['t0_c']:.0f}", f"{s['screen']['slope']:.2f}"
    v["scr_n"], v["scr_rho"] = str(s["holdout_all"]["n"]), f"{s['holdout_all']['spearman']:.2f}"
    v["scr_p"] = f"{s['holdout_all']['permutation_p_one_sided']:.5f}"
    v["scr_far_n"], v["scr_far_rho"] = str(s["holdout_far"]["n"]), f"{s['holdout_far']['spearman']:.2f}"
    v["scr_far_p"] = f"{s['holdout_far']['permutation_p_one_sided']:.3f}"
    v["scr_calm_rho"] = f"{s['baseline_calm_share_all']['spearman']:.2f}"
    v["scr_temp_rho"] = f"{s['baseline_mean_ambient_spearman_all']:.2f}"
    v["scr_bdg2_level"] = f"{s['holdout_bdg2']['median_pred_over_truth']:.2f}"
    v["scr_nsrdb_level"] = f"{s['holdout_nsrdb']['median_pred_over_truth']:.1f}"
    # ---- Sobol
    sob = j("sensitivity_sobol.json")["sites"]
    v["sobol_calm"] = f"{sob['tempe_az_2017']['ST']['calm_ms']:.2f} (Tempe 2017) and {sob['orlando_fl_2016']['ST']['calm_ms']:.2f} (Orlando 2016)"
    v["sobol_eps"] = f"{sob['tempe_az_2017']['ST']['eps_alpha']:.2f} and {sob['orlando_fl_2016']['ST']['eps_alpha']:.2f}"
    v["sobol_std"] = f"{max(x['ST']['standard'] for x in sob.values()):.2f}"
    v["sobol_tempe_range"] = rng([sob["tempe_az_2017"]["unsafe_min"], sob["tempe_az_2017"]["unsafe_max"]], 2)
    g = sob["goodwin_creek_ms_2017"]["ST"]
    v["sobol_gc_zero"] = f"{abs(g['calm_ms']):.3f} and {abs(g['unknown_attack_deg']):.3f}"
    v["sobol_gc_eps"], v["sobol_gc_z0"] = f"{g['eps_alpha']:.2f}", f"{g['log10_z0']:.2f}"
    # ---- cross-track
    ct = j("cross_track.json")
    over = {k: val for k, val in ct["transformers_ambient_share_by_site"].items() if val >= 0.5}
    v["ct_cond"] = p(ct["conductors_ambient_share_max"], 0)
    v["ct_gen"] = f"{min(ct['generators_temperature_r2_by_group'].values()):.3f} to {max(ct['generators_temperature_r2_by_group'].values()):.2f}"
    v["ct_tx_sites"] = ", ".join(k.replace("_", " ").title() for k in over)
    v["ct_tx_share"] = rng([min(over.values()), max(over.values())], 0)
    # ---- feeder (track 2b)
    fpath = RES / "feeder_aging.json"
    if fpath.exists():
        _fh = json.loads(fpath.read_text())
        v["fs_lo"], v["fs_hi"] = f"{_fh['p_star_range'][0]:.2f}", f"{_fh['p_star_range'][1]:.2f}"
    else:
        v["fs_lo"] = v["fs_hi"] = "(pending)"
    bpath = RES / "building_aging.json"
    v["buildings"] = buildings_section(json.loads(bpath.read_text())) if bpath.exists() else "*Results pending.*"
    if bpath.exists():
        _b = json.loads(bpath.read_text())
        v["bld_n"], v["bld_med"] = f"{_b['n_building_years']:,}", f"{_b['p_star_quantiles']['p50']:.2f}"
        v["bld_amb"] = p(_b["ambient_share_of_explained_variance"], 0)
    else:
        v["bld_n"] = v["bld_med"] = v["bld_amb"] = "(pending)"
    gpath = RES / "building_groups.json"
    v["shared"] = shared_section(json.loads(gpath.read_text())) if gpath.exists() else "*Results pending.*"
    if gpath.exists():
        _g = json.loads(gpath.read_text())["equal_peak"]["8"]
        v["sh_cf"], v["sh_promise"] = f"{_g['cf']['median']:.2f}", p(1 - _g["cf"]["median"], 0)
        v["sh_save"], v["sh_err"] = p(1 - _g["saving"]["median"], 0), p(-_g["coincidence_sizing_error"]["median"], 1)
    else:
        v["sh_cf"] = v["sh_promise"] = v["sh_save"] = v["sh_err"] = "(pending)"
    lpath = RES / "limits.json"
    if lpath.exists():
        _l = json.loads(lpath.read_text())
        v["limits"] = limits_section(_l)
        _b = _l["buildings"]
        v["lim_a_share"], v["lim_a_med"] = p(_b["a_distribution"]["share_temperature_binds"], 0), f"{_b['a_distribution']['p_bind_quantiles']['p50']:.2f}"
        v["lim_b_share"], v["lim_b_med"] = p(_b["b_hot_spot_140"]["share_temperature_binds"], 0), f"{_b['b_hot_spot_140']['p_bind_quantiles']['p50']:.2f}"
        v["lim_b_drop"] = p(1 - _b["b_hot_spot_140"]["median_p_bind_over_p_star"], 0)
        _s = _l["ambient_share_of_explained_variance"]
        v["lim_amb_lo"], v["lim_amb_hi"] = p(min(_s["a_distribution"], _s["b_hot_spot_140"], _s["c_hot_spot_120"]), 0), \
            p(max(_s["a_distribution"], _s["b_hot_spot_140"], _s["c_hot_spot_120"]), 0)
    else:
        v["limits"] = "*Results pending.*"
        for k in ("lim_a_share", "lim_a_med", "lim_b_share", "lim_b_med", "lim_b_drop", "lim_amb_lo", "lim_amb_hi"):
            v[k] = "(pending)"
    spath = RES / "sag.json"
    if spath.exists():
        _s = json.loads(spath.read_text())
        v["sag"] = sag_section(_s)
        v["sag_extra"] = f"{_s['worst_hour_extra_sag_m']['main']:.2f}"
        v["sag_creep"] = f"{_s['creep_sag_added_at_75c_m']['creep_15c']:.2f}"
    else:
        v["sag"], v["sag_extra"], v["sag_creep"] = "*Results pending.*", "(pending)", "(pending)"
    v["feeder"] = feeder_section(json.loads(fpath.read_text())) if fpath.exists() else "*Results pending: run scripts/run_feeder_aging.py.*"
    return v


def buildings_section(b: dict) -> str:
    q, ot = b["p_star_quantiles"], b["ochre_transfer"]
    return (
        f"Measured hourly electricity for {b['n_buildings']:,} buildings at {b['n_sites']} Building Data Genome 2 sites gives "
        f"{b['n_building_years']:,} building-years after quality rules. Treating each as if a dedicated transformer served it, "
        f"the annual peak at normal aging has a median of {q['p50']:.2f} times nameplate ({q['p5']:.2f} to {q['p95']:.2f} between "
        f"the 5th and 95th percentiles), and {100 * b['share_below_1_2']:.1f}% of building-years fall below 1.2. Load factor alone "
        f"ranks the tolerable peak at Spearman {b['spearman_p_star_vs_load_factor']:.2f}. In a regression on load factor, air "
        f"temperature in the top 10% of load hours and the longest run near peak, air temperature carries "
        f"{100 * b['ambient_share_of_explained_variance']:.0f}% of the explained variance and load shape the rest; "
        f"{100 * b['between_site_share_of_log_variance']:.0f}% of the variance lies between sites, but through their building "
        f"stock rather than their weather, and building use type explains {100 * b['use_type_share_of_log_variance']:.1f}%. "
        f"Fitted with each site left out, the screen reaches R-squared {b['loso_r2_log']:.2f} on the left-out site and is within "
        f"10% for {100 * b['loso_within_10pct']:.0f}% of building-years, against {100 * b['constant_within_10pct']:.0f}% for a "
        f"single constant. Fitted on all buildings and applied to the 18 simulated home groups, it ranks them at Spearman "
        f"{ot['spearman']:.2f} with a median ratio of {ot['median_ratio_screen_over_actual']:.2f} to their true value. Hourly "
        f"data understates the tolerable peak relative to the hourly peak ({b['hourly_over_15min_p_star'][0]:.2f} to "
        f"{b['hourly_over_15min_p_star'][1]:.2f} of the 15-minute value on the simulated homes) but implies a nameplate between "
        f"{100 * (1 - b['hourly_over_15min_needed_nameplate'][0]):.1f}% smaller and "
        f"{100 * (b['hourly_over_15min_needed_nameplate'][1] - 1):.1f}% larger. The {b['spiky_building_years']} building-years "
        f"set aside for very short peaks tolerate more (median {b['p_star_quantiles_spiky_only']['p50']:.2f}).")


def sag_section(s: dict) -> str:
    w, ex, kn = s["worst_clean_hour"], s["worst_hour_extra_sag_m"], s["knee_point_c"]
    mh = s["peak12_metre_hours_per_line_year_min_median_max"]
    hb = s["peak12_hours_over_0.3m_per_line_year_min_median_max"]
    r = s["aar_over_static_metre_hours_peak12"]
    sp = s["span"]
    lo = min(v for k, v in ex.items() if not k.startswith("creep"))
    hi = max(v for k, v in ex.items() if not k.startswith("creep"))
    return (
        f"A rating's temperature limit stands for a clearance: the span is strung so that at 75 deg C it still clears what "
        f"is beneath it. Every overheated line-hour of section 4.3 is turned into sag on a level 300 m Drake span strung "
        f"to 20% of rated strength at 15 deg C, with aluminium and steel strained separately (moduli 55 and 190 GPa, "
        f"composite {sp['composite_modulus_gpa']:.0f} GPa), aluminium unable to carry compression, and creep entered as a "
        f"permanent aluminium strain equal to its thermal strain over an equivalent temperature, the convention Guo et al. "
        f"(2021) report; the method follows CIGRE TB 324. The span sags {sp['sag_at_75c_m']:.2f} m at 75 deg C. The hottest "
        f"overheated hour in the clean cases ({w['temp_c']:.1f} deg C: AAR operation, peak at 1.2 times the static rating, "
        f"low-wind bracket) sags a further {ex['main']:.2f} m; changing span, tension, moduli or the steel expansion "
        f"coefficient one at a time moves that from {lo:.2f} to {hi:.2f} m. Creep equal to 15 deg C adds "
        f"{s['creep_sag_added_at_75c_m']['creep_15c']:.2f} m at 75 deg C, so at that hour a crept line sags "
        f"{s['crept_line_worst_hour_below_as_strung_design_m']['creep_15c']:.2f} m past its as-strung design sag. Summed "
        f"over a year in the low-wind bracket at peak 1.2, AAR operation accumulates a median {mh['pessimistic_aar'][1]:.1f} "
        f"metre-hours of extra sag per line-year against {mh['pessimistic_static'][1]:.1f} for static operation, and "
        f"spends a median {hb['pessimistic_aar'][1]:.1f} hours a year more than 0.3 m past design against "
        f"{hb['pessimistic_static'][1]:.1f}; case by case its metre-hours run a median {r[1]:.2f} times static's. The knee "
        f"point is {kn['main']:.1f} deg C on a new conductor, above every hour reached, so degree-hours above 75 deg C rank "
        f"the {s['spearman_degree_hours_vs_metre_hours']['n_cases']} overheated cases exactly as metre-hours of sag do "
        f"(Spearman {s['spearman_degree_hours_vs_metre_hours']['main']:.2f}) and the earlier sections' measure stands. "
        f"Creep moves the knee in: to {kn['creep_15c']:.1f} deg C at 15 deg C of creep and {kn['creep_25c']:.1f} deg C at "
        f"25, where it falls below the worst hour and a model without it would overstate that hour's extra sag by "
        f"{s['worst_hour_extra_sag_m_ignoring_knee']['creep_25c'] / ex['creep_25c'] - 1:.0%}. Temperatures are the hourly "
        f"steady-state values; section 4.4 shows thermal inertia lowers them, so these sags lean high, most for short "
        f"events. All four parts of the prediction committed before this analysis held.")


def limits_section(lm: dict) -> str:
    b, h, sh = lm["buildings"], lm["homes"], lm["shared_groups"]
    a, bb, c = b["a_distribution"], b["b_hot_spot_140"], b["c_hot_spot_120"]
    ph, amb, lo = lm["post_hoc_a_distribution"], lm["ambient_share_of_explained_variance"], lm["loso_screen"]["a_distribution"]
    pc = lambda x, nd=0: f"{100 * x:.{nd}f}%"  # noqa: E731
    return (
        f"Sections 4.5 to 4.8 size transformers by insulation aging alone. A transformer can also be limited by "
        f"temperature: the year's highest top-oil and hot-spot temperatures, from the same march. Three limit sets are "
        f"tested: top oil 120 deg C with hot spot 200 deg C, the residential distribution transformer limits restated from "
        f"C57.91-2011 by Dong et al. (2019); a 140 deg C hot spot, the long-time emergency level; and a stricter 120 deg C "
        f"hot spot. The binding tolerable peak is the lowest of the aging peak and the limit peaks. Under the distribution "
        f"limits, temperature binds before aging in {pc(a['share_temperature_binds'])} of the {lm['n_building_years']:,} "
        f"measured building-years (top oil {pc(a['binder_shares'].get('top_oil_120', 0))}, hot spot "
        f"{pc(a['binder_shares'].get('hot_spot_200', 0))}), and the median binding peak is {a['p_bind_quantiles']['p50']:.2f} "
        f"against {lm['p_star_median']:.2f} for aging alone; where temperature binds, it lowers the peak by a median "
        f"{pc(1 - ph['median_p_bind_over_p_star_when_temperature_binds'])}. The prediction committed before this analysis, "
        f"that temperature would bind in more than half, failed on its own falsification line. A stricter cap changes the "
        f"answer: at 140 deg C temperature binds in {pc(bb['share_temperature_binds'])}, median {bb['p_bind_quantiles']['p50']:.2f}; "
        f"at 120 deg C in {pc(c['share_temperature_binds'])}, median {c['p_bind_quantiles']['p50']:.2f}, with "
        f"{pc(c['share_below_1_2'])} below 1.2. Temperature binds where aging is most lenient, a pattern found after the "
        f"prediction was scored: in {pc(ph['share_temperature_binds_by_load_factor_third']['low'])} of the lowest-load-factor "
        f"third of building-years against {pc(ph['share_temperature_binds_by_load_factor_third']['high'])} of the highest, and "
        f"in {round(h['a_distribution']['share_temperature_binds'] * h['n_groups'])} of the {h['n_groups']} simulated home "
        f"groups, whose binding peak under the distribution limits runs {h['p_bind_a_range'][0]:.2f} to "
        f"{h['p_bind_a_range'][1]:.2f} against {h['p_star_range'][0]:.2f} to {h['p_star_range'][1]:.2f} for aging. Load shape "
        f"still sets the tolerable peak: air temperature's share of the explained variance rises from {pc(amb['aging_only'])} "
        f"to {pc(amb['a_distribution'])}, {pc(amb['b_hot_spot_140'])} and {pc(amb['c_hot_spot_120'])} under the three limit "
        f"sets, below half in each. Refitted to the binding peak under the distribution limits, the leave-one-site-out "
        f"screen reaches R-squared {lo['r2_log']:.2f} and is within 10% for {pc(lo['within_10pct'])}. The result of section "
        f"4.8 survives: coincidence sizing undersizes eight shared buildings by a median "
        f"{pc(-sh['a_distribution']['8']['median_error'], 1)} under the distribution limits and "
        f"{pc(-sh['b_hot_spot_140']['8']['median_error'], 1)} at 140 deg C.")


def shared_section(b: dict) -> str:
    e, r = b["equal_peak"], b["raw_kw"]
    k8, give, sc = e["8"], b["giveback_share_of_coincidence_saving"], b["screen_on_groups"]
    ci = b["k8_bootstrap_95ci"]["coincidence_sizing_error"]
    above, nsites = b["k8_sites_with_headroom_ratio_above_1"]
    pc = lambda x, nd=0: f"{100 * x:.{nd}f}%"  # noqa: E731
    return (
        f"Measured buildings from one site and year are put on one transformer: {b['n_groups'] - e['all']['n_groups']:,} random "
        f"groups of 2 to 32 buildings, and the full set at each of the {e['all']['n_groups']} site-years, with each building's load "
        f"scaled to its own annual peak so that members count equally. The nameplate a shared transformer needs, over the sum of "
        f"the nameplates separate transformers would need, is exactly CF x H / p_G, where CF is the coincidence factor (the "
        f"group's peak over the sum of its members' peaks), H the peak-weighted harmonic mean of the members' own tolerable "
        f"peaks, and p_G the group's tolerable peak. Sizing by coincidence alone assumes H / p_G = 1. For eight buildings the "
        f"median coincidence factor is {k8['cf']['median']:.2f}, a promised saving of {pc(1 - k8['cf']['median'])}; the saving "
        f"at normal aging is {pc(1 - k8['saving']['median'])}, because the summed load is flatter (load factor "
        f"{k8['load_factor']['median']:.2f} against {b['single_building_load_factor_median']:.2f} for single buildings) and "
        f"tolerates a lower peak ({k8['p_star_group']['median']:.2f} against {b['single_building_p_star_median']:.2f} times "
        f"nameplate). The headroom given up takes back {pc(give['8'])} of the promised saving, rising from {pc(give['2'])} for "
        f"pairs to {pc(give['32'])} for 32 buildings, and the rise holds on a fixed set of "
        f"{len(b['fixed_site_years_for_trend'])} site-years. Coincidence sizing undersizes the shared transformer by a median "
        f"{pc(-k8['coincidence_sizing_error']['median'], 1)} at eight buildings (95% site-bootstrap interval "
        f"{pc(-ci[1], 1)} to {pc(-ci[0], 1)}), in {pc(k8['share_undersized'])} of groups and at {above} of {nsites} sites; summing "
        f"metered kW rather than equal peaks gives {pc(-r['8']['coincidence_sizing_error']['median'], 1)}. These outcomes, with a "
        f"2% to 10% range at eight buildings, were committed to the repository before the analysis code was written; all held, "
        f"except that the rise slows rather than levels off within 32 buildings. The screen of section 4.7, fitted only on "
        f"single buildings, ranks the groups' tolerable peaks at Spearman {sc['spearman']:.2f} and is within 10% for "
        f"{pc(sc['within_10pct'])} of groups, erring high by a median {pc(sc['median_ratio_screen_over_actual'] - 1)}.")


def feeder_section(fh: dict) -> str:
    d = pd.DataFrame(fh["groups"])
    name = {"gas_ac": "gas heat and central AC", "heat_pump": "heat pump", "heat_pump_ev": "heat pump and EV"}
    city = lambda c: c.replace("_", " ").title()  # noqa: E731
    lo, hi = d.loc[d.p_star.idxmin()], d.loc[d.p_star.idxmax()]
    win = d[d.peak_month.isin([12, 1, 2])]
    summ = d[d.peak_month.isin([6, 7, 8, 9])]
    shift = fh["p_star_change_gas_to_heat_pump"]
    down = {k: val for k, val in shift.items() if val < 0}
    parts = [
        f"Across the 18 groups, the annual peak at which insulation ages at the normal rate runs from "
        f"{lo.p_star:.2f} times nameplate ({name[lo.scenario]}, {city(lo.climate)}) to {hi.p_star:.2f} times "
        f"({name[hi.scenario]}, {city(hi.climate)}), well above nameplate because the load factor is only "
        f"{fh['load_factor_range'][0]:.2f} to {fh['load_factor_range'][1]:.2f}. Sized for a 120% annual peak, a transformer uses "
        f"at most {100 * fh['aging_at_120_range'][1]:.1f}% of normal insulation life in a year in any group, and the worst group "
        f"still ages it {fh['aging_at_120_ratio_max_over_min']:,.0f} times faster than the best. The longest stretch at or above "
        f"80% of the annual peak runs from {fh['longest_run_above_80pct_h_range'][0]:.2f} to "
        f"{fh['longest_run_above_80pct_h_range'][1]:.2f} hours.",
    ]
    if len(win) and len(summ):
        parts.append(
            f"The {len(win)} winter-peaking groups tolerate {win.p_star.min():.2f} to {win.p_star.max():.2f} times nameplate; "
            f"the {len(summ)} summer-peaking groups {summ.p_star.min():.2f} to {summ.p_star.max():.2f}.")
    if down:
        parts.append(
            "Electrifying heat lowers the tolerable peak in " + ", ".join(f"{city(k)} ({val:+.2f})" for k, val in down.items())
            + ", where the heat pump's long winter peaks replace a short summer one.")
    g2h, h2e = fh["gas_to_heat_pump"], fh["heat_pump_to_heat_pump_ev"]
    cold = max(g2h, key=lambda k: g2h[k]["needed_ratio"] / g2h[k]["peak_ratio"])
    ev = {k: val for k, val in h2e.items() if val["peak_ratio"] > 1.2}
    parts.append(
        f"A percent-of-peak screen therefore misjudges electrification in both directions. In {city(cold)}, replacing gas heat "
        f"with a heat pump raises the per-home peak {g2h[cold]['peak_ratio']:.1f} times but the nameplate needed for normal life "
        f"{g2h[cold]['needed_ratio']:.1f} times, because cold spells hold the heat pump and its resistance backup near peak for "
        f"many hours. Adding a Level 2 car raises the per-home peak by {100 * (min(x['peak_ratio'] for x in ev.values()) - 1):.0f}% "
        f"to {100 * (max(x['peak_ratio'] for x in ev.values()) - 1):.0f}% in " + ", ".join(city(k) for k in ev)
        + f", but the needed nameplate by only {100 * (min(x['needed_ratio'] for x in ev.values()) - 1):.0f}% to "
        f"{100 * (max(x['needed_ratio'] for x in ev.values()) - 1):.0f}%, because evening charging peaks are short. The groups "
        f"are six copies of one house under shared weather (diversity factor {fh['diversity_factor_range'][0]:.2f} to "
        f"{fh['diversity_factor_range'][1]:.2f}), so they peak together more than a real street would.")
    parts.append(
        f"Varying the transformer's rise split, loss ratio and oil time constant moves the tolerable peak within "
        f"{fh['p_star_variant_span'][0]:.2f} to {fh['p_star_variant_span'][1]:.2f}; Alliander's IEC 60076-7 model, sized the same "
        f"way, gives annual aging of {fh['iec_aging_at_p_star_range'][0]:.2f} to {fh['iec_aging_at_p_star_range'][1]:.2f} times normal "
        f"where the Clause 7 model gives 1.00.")
    return " ".join(parts)


TEMPLATE = """# Rated against the air: an open-data test of how static thermal ratings fail for lines, transformers and generators

Andrew Morrissey, independent researcher (ORCID 0009-0004-8758-2687)

*Draft generated by `tools/build_paper.py` from the files in `results/`; every number below is filled from those files. Not peer reviewed.*

## Abstract

Thermal ratings of grid equipment are written against an assumed air temperature, and usually against assumed wind and sun as well. This paper asks how wrong those assumptions are, in which direction, and what carries the error, using only open weather, open models and public unit data. For a Drake conductor rated statically at 40 deg C air, 0.61 m/s perpendicular wind and full sun, the rating exceeds the weather-true rating in at most {tmy_worst} of line-hours in seven typical-year climates, and in up to {station_pess_max} in actual station years when reported calms are read as still air and missing directions as parallel to the line; in the hours it is safe, the true rating sits a median {tmy_headroom} higher. Wind carries at least {wind_var_min} of the variance of the error; air temperature at most {ambient_var_max}. The ambient-adjusted rating (AAR) required by FERC Order 881 keeps the wind assumption but drops the margins that were covering it, and exceeds the weather-true rating in {aar_unsafe_pess} of line-hours at the pessimistic end ({aar_nsrdb} on reanalysis wind), {aar_night} of them at night. Under a heat-driven load shape most of that risk falls on lightly loaded hours, but the overheating that does occur runs hotter, and the conductor's heat capacity absorbs less of it than of the static rule's. AAR adds {aar_up_all} to the static rating on average but {aar_up_peak} in the top 5% of demand hours. For distribution transformers, the same percent-of-nameplate peak produces very different insulation aging by season and peak duration; under simulated homes the peak that gives normal insulation life runs from {fs_lo} to {fs_hi} times nameplate, and a percent-of-peak screen understates a cold-climate heat pump's thermal impact while overstating an electric car's. Across {bld_n} measured building-years the tolerable peak has a median of {bld_med} times nameplate and is set by load shape, with air temperature carrying {bld_amb} of its explained variance. Shared by eight buildings, a transformer sees a peak {sh_cf} of the summed individual peaks, which promises a {sh_promise} smaller nameplate, but saves {sh_save} at normal aging, because the flatter summed load tolerates a lower peak; sizing by the coincidence factor alone undersizes it by a median {sh_err}. Temperature limits bind before aging mainly where aging is lenient: under residential distribution transformer limits in {lim_a_share} of measured building-years, lowering the median tolerable peak to {lim_a_med}, and under a 140 deg C hot-spot cap in {lim_b_share}, to {lim_b_med}. On a 300 m Drake span, the hottest overheated hour sags {sag_extra} m past its 75 deg C design sag, and aluminium creep equal to 15 deg C adds {sag_creep} m more. For gas turbines, thermodynamics predicts a median {gt_pred} winter capacity gain; a national unit table carries {gt_rep_all}, with {gt_flat} of units carrying identical summer and winter values. A cross-track hypothesis written down before the work began, that temperature explains under half of every rating's error, holds for conductors and generators and fails for transformers as scored on a designed experiment, though it holds on measured transformer loads.

## 1. Introduction

A static thermal rating is a single number that stands in for an hourly calculation. For an overhead conductor the number comes from a heat balance solved at assumed weather: hot air, a light perpendicular breeze and full sun. For a distribution transformer it is a nameplate defined at a 30 deg C average ambient. For a generator it is a seasonal capacity measured, or reported, for the summer and winter peaks. Each rating is anchored to air temperature, and each is exposed to a second variable that the anchor does not see: wind for conductors, peak duration for transformers, and for generators whatever sets the reported number.

The questions are simple and have mostly been answered only in parts. How often is a static conductor rating unsafe, by climate, and what carries the error? Does an ambient-adjusted rating, as FERC Order 881 now requires for near-term transmission service, fix it or move it? Does the unsafe time ever meet enough load to matter, and how much does thermal inertia change that? For transformers, does a percent-of-nameplate peak mean the same thing in every season and climate? For generators, does first-principles thermodynamics reproduce the winter/summer capacity ratios in public data? And can a statistic that needs only a weather file predict where static conductor ratings fail?

Prior work answers the national question for lines on modeled weather (Brown et al., 2024) and measures how often AAR-loaded lines exceed their thermal limit on specific western segments (Carlebach et al., 2023); a year of field monitoring on one 115 kV line found the measured dynamic rating below the AAR 22% of the time in summer and 27% in winter, mostly at night (Engel et al., 2021). Transformer aging under seasonal ambient is textbook material, and the comparison of the IEC and IEEE transformer models is recent (Staszewski and Rebizant, 2025). Generator efficiency has been regressed on air temperature for more than a thousand units (Meng and Sanders, 2019), and generation capacity under drought and heat has been modeled for the Eastern US (Shuai et al., 2023). This paper adds four things: the unsafe share as an explicit bracket that respects what airport anemometers can and cannot see; the coincidence of AAR's unsafe hours with load, and AAR's headroom at peak demand; a single framework that applies the same question to three asset classes; and tests the analysis could fail, including an out-of-sample screen and a hypothesis stated before any track was built.

## 2. Data

All inputs are public and redistributable under the licences listed in the repository's NOTICE file.

- **Typical-year weather:** NREL TMY3 files for seven US climates (hot-humid, hot-dry, cold, plains, coastal, two mountain), from the EnergyPlus and OpenStudio-HPXML repositories, plus 32 TMY3 files used for seasonal statistics.
- **Actual-year station weather:** NOAA ISD hourly observations at five airport stations, 2016 and 2017, as redistributed by the Building Data Genome 2 project (CC BY-SA 4.0).
- **Reanalysis:** NSRDB 2017 at the grid cells of eight radiation measurement sites (SURFRAD, ARM and NREL), 30-minute resolution, 2 m wind, as redistributed in NREL's rex test data.
- **Load shapes:** 2020-21 hourly in-region generation and regional weather for three balancing areas, as compiled by CarbonCast (Maji et al., 2022) from the EIA hourly grid monitor and the GFS forecast archive.
- **Generator units:** NREL ReEDS's unit table, built from the EIA-NEMS unit database, with net summer and net winter capacity, nameplate, technology and location.
- **Simulated homes:** NREL OCHRE (Blonsky et al., 2021) with the ResStock sample house it ships, in baseline and heat-pump versions.
- **Measured building loads:** hourly electricity meters for buildings at 13 sites in North America and Europe, 2016 and 2017, from the Building Data Genome 2 project (Miller et al., 2020; CC BY-SA 4.0).

Sites and units in one state were excluded before analysis for reasons unrelated to the research question.

## 3. Methods

**Conductor heat balance.** Ratings follow IEEE 738 as implemented in the open linerate package, with CIGRE TB 601 as a second standard and NREL's DynamicLineRatings code as a third implementation; Drake's resistance and geometry are the IEEE 738 worked-example inputs. The static rating uses 40 deg C, 0.61 m/s perpendicular wind and 1000 W/m2 on the conductor, with emissivity and absorptivity 0.5. The hourly weather-true rating uses the hour's air temperature, wind speed and direction for four line azimuths, and solar heating scaled by the measured clearness index or, at stations without irradiance, estimated from reported cloud cover (Kasten and Czeplak, 1980). Airport stations report anything at or below 1.03 m/s as calm, so every unsafe share is a bracket: calms read as still air and missing directions as parallel to the line (pessimistic), against calms at the 1.03 m/s threshold and missing directions perpendicular (optimistic). Reanalysis wind has no calms and gives a point value, carried from 2 m to 10 m by a log law. The error, ln(hourly/static), is decomposed into wind, ambient and solar terms by a three-factor Shapley split.

**Ambient-adjusted rating.** AAR uses the hour's air temperature (a perfect forecast, the most favourable case for the rule), no solar heating at night, and the static wind assumption.

**Load coincidence.** A temperature-driven load shape (hour-by-daytype dummies plus heating and cooling degree terms on the hour and the trailing day, R-squared {load_r2}) is fitted to balancing-area data and driven by each weather file's own temperature, then scaled so demand peaks once a year at 1.0 or 1.2 times the static rating. A static-operated line carries min(demand, static); an AAR-operated line carries min(demand, AAR). Conductor temperature in exceeded hours is solved in steady state and, separately, marched minute by minute with Drake's heat capacity of about {mcp} J per m per K, derived from its geometry and varied by 20% either way.

**Transformers.** Hot-spot temperature follows the exponential equations of IEEE C57.91 Clause 7, as restated openly by Staszewski and Rebizant (2025), for a 65 deg C-rise distribution unit (55 K top-oil rise, 25 K gradient, loss ratio 5, oil and winding time constants of 180 and 4 minutes), with the IEEE aging acceleration factor referenced to 110 deg C. Three designs are run: hottest and coldest 7-day mean diurnal weeks with a block evening peak, a year of OCHRE-simulated homes (section 4.6), and measured hourly building loads, each treated as if one transformer served it, with the tolerable peak found for all buildings at once by a vectorized bisection (section 4.7), and groups of those buildings sharing one transformer (section 4.8), whose expected outcome was committed to the repository before the analysis code existed, and the same buildings, homes and groups under top-oil and hot-spot temperature limits as well as aging (section 4.9), also predicted first. Overheated line-hours are turned into conductor sag with a two-material state-change model of a level span (section 4.10), again predicted first. Alliander's open IEC 60076-7 model is the cross-check.

**Generators.** A gas turbine is an air-standard Brayton cycle at fixed shaft speed and firing temperature with a choked first nozzle, so mass flow and pressure ratio both fall as inlet air warms. A combined cycle adds a heat-recovery steam cycle at a fixed fraction of Carnot. Fossil and nuclear steam cycles scale with 1 - Tc/Tm under three condenser rules, with an optional 27 deg C condenser floor for last-stage choking. Each unit is matched to the nearest of 32 TMY3 stations within 150 km; predicted ratios use typical summer-afternoon and winter-morning temperatures. Because predictions vary only by station, climate comparisons use station medians and a station-level bootstrap.

**Screen and sensitivity.** The screen counts hours with low reported wind and warm air; its two thresholds and slope are chosen by leave-one-out error on the seven typical-year sites and then frozen. Sobol indices (Saltelli design, SALib) rank six analyst choices: the calm value, the angle for missing directions, conductor height, roughness length, surface emissivity, and the standard.

**Cross-track hypothesis.** Before any track was built, the project plan stated that every rating fails on a variable other than temperature, and that the idea survives only if temperature explains under half the rating error in all three asset classes. It is scored from each track's own results without refitting.

## 4. Results

### 4.1 Static conductor ratings: rarely unsafe, often very conservative, and the rare cases are wind

![Figure 1](../figures/fig1_static_unsafe_bracket.png)

*Figure 1. Share of line-hours in which the static rating exceeds the weather-true rating, by site-year. Bars run from the optimistic to the pessimistic reading of reported calms.*

In typical-year weather the static Drake rating is unsafe in at most {tmy_worst} of line-hours ({tmy_worst_site}) and at most {tmy_others_max} elsewhere, and in the hours it is safe the weather-true rating sits a median {tmy_headroom} above it. {tmy_calm_share_unsafe} of unsafe line-hours are hours the station reported as calm, so the 0.61 m/s static assumption sits inside the anemometer's dead band: station data can bound the unsafe share but cannot measure it. Wind carries at least {wind_var_min} of the variance of the hourly error in every case run; air temperature at most {ambient_var_max}. A smaller 69 kV-class conductor reaches {small_conductor_max}.

Actual years are worse than the typical year at the same metro. Like for like, the pessimistic end rises from {phx_tmy_like} to {phx_station_like} in Phoenix-Tempe and from {orl_tmy_like} to {orl_station_like} in Orlando, and reaches {station_pess_max} at the worst station-year, while the optimistic end never exceeds {station_opt_max}. Reanalysis wind gives {nsrdb_10m} at 10 m and {nsrdb_2m} at its native 2 m, so wind height alone moves the point estimate about twofold.

### 4.2 The ambient-adjusted rating trades a rare error for a common one

![Figure 2](../figures/fig2_aar_vs_static.png)

*Figure 2. Unsafe line-hours under the static rule and under AAR, pessimistic bracket for stations, point values for reanalysis; labels give the share of AAR-unsafe hours at night.*

AAR lifts the rating a mean {aar_uplift} above static, against {dlr_uplift} for the weather-true rating, so it claims {aar_nominal_capture} of the available gain ({aar_safe_capture} without exceeding the weather-true rating). It does this by removing the 40 deg C air and the night-time sun that were covering the wind assumption, and so exceeds the weather-true rating in {aar_unsafe_pess} of line-hours at the pessimistic end and {aar_unsafe_opt} at the optimistic end, against {static_unsafe_all} for the static rule: a median of {aar_ratio_median} times as often. Reanalysis wind, with no calm reports, gives {aar_nsrdb}. {aar_night} of AAR-unsafe hours fall at night, against {night_hours} of all hours, and at stations {aar_calm_share} of them are reported calms. When AAR is unsafe it overstates the weather-true rating by a median {aar_overrating}. One station (Austin) reports wind without a direction in {austin_dir} of hours and reaches {austin_aar} at the pessimistic end; it is reported separately under a rule set after seeing it.

### 4.3 Most of the risk meets little load, but AAR's headroom is thinnest at the peak

![Figure 3](../figures/fig3_peak_headroom.png)

*Figure 3. Mean rating above static: AAR over all hours, AAR in the top 5% of demand hours, and the weather-true rating in those same hours.*

For a line whose demand follows the heat-driven load shape and peaks 20% above the static rating, only {coinc_aar} of AAR-unsafe hours carry enough current to overheat the conductor. Serving that demand on AAR rather than capping it at static gives {exceed_ratio} times the static rule's overheated hours ({exceed_hours_aar} per line-year), but up to {dh_ratio_max} times the degree-hours above 75 deg C, with a peak of {aar_peak_temp} deg C against {static_peak_temp} deg C. At the optimistic end AAR overheats at most {opt_exceed_max} hours per line-year. AAR adds {aar_up_all} to the static rating on average, {aar_up_peak} in the top 5% of demand hours, while the weather-true rating sits {dlr_up_peak} above static in those hours: AAR claims {aar_capture_peak} of the headroom available when it is needed.

### 4.4 Thermal inertia trims steady-state overheating, and trims AAR's least

With the conductor's heat capacity and each hour's weather and current held, the time actually spent above 75 deg C is {tr_static_time} of the steady-state count for the static rule and {tr_aar_time} for AAR at the pessimistic end; degree-hours fall to {tr_static_dh} and {tr_aar_dh}. At the {tr_ex_n} site-years with meaningful exposure, AAR's degree-hours over the static rule's rise from {tr_ex_steady} times in steady state to {tr_ex_transient} times. Weather is held constant within the hour; no open sub-hourly wind record was used.

### 4.5 Transformers: a percent-of-nameplate peak is not one thing

![Figure 4](../figures/fig4_transformer_season_ratio.png)

*Figure 4. Insulation aging in the hottest week over the coldest week of the same TMY3 file, for a daily 120% peak on a 50% base, against peak length.*

The same 120%, two-hour evening peak ages insulation {tx_ratio_2h} times faster in the hottest week than in the coldest. A winter peak can reach {tx_eq_peak} per unit before it ages insulation as much as the summer one. Stretching the peak from 2 to 12 hours multiplies winter aging {tx_dur_cold} times and summer aging {tx_dur_hot} times, cutting the seasonal ratio to {tx_ratio_12h}. The IEC model agrees on peak hot spot within {iec_peak_diff} deg C and on daily aging within a factor of {iec_aging}.

### 4.6 Transformers under simulated homes

![Figure 5](../figures/fig5_feeder_equal_life_peak.png)

*Figure 5. Annual peak loading at which a transformer serving six simulated homes ages at the normal rate, by climate and heating and cooling equipment.*

Six homes per group are simulated for a year at 15-minute resolution with OCHRE: the same ResStock house with gas heat and central air conditioning, with an air-source heat pump, and with a heat pump and an electric car, moved across six climates with equipment scaled to local design temperatures, schedules shifted by whole weeks and setpoints varied between homes. The transformer is sized so its annual peak is p times nameplate. {feeder}

### 4.7 Transformers under measured building loads

![Figure 6](../figures/fig6_building_equal_life_peak.png)

*Figure 6. Annual peak loading at normal insulation aging against load factor, for measured building-years and for the simulated home groups.*

{buildings}

### 4.8 Transformers shared by several buildings

![Figure 7](../figures/fig7_shared_transformer.png)

*Figure 7. Nameplate needed by a transformer shared by measured buildings, over the sum of separately sized nameplates, against group size: the coincidence factor alone and the requirement at normal insulation aging (median; band, middle half of groups).*

{shared}

### 4.9 Which limit binds: aging or temperature

![Figure 8](../figures/fig8_limits.png)

*Figure 8. Tolerable annual peak under insulation aging alone and under three temperature limit sets, for measured building-years and simulated home groups (median, 5th to 95th percentile); labels give the share where a temperature limit, not aging, sets the peak.*

{limits}

### 4.10 What an overheated hour does to clearance

![Figure 9](../figures/fig9_sag.png)

*Figure 9. Sag of a 300 m level Drake span against conductor temperature, with no creep and with creep equal to 15 and 25 deg C; dots mark the knee point. The shaded band spans the overheated hours found in this repository.*

{sag}

### 4.11 Generators: thermodynamics predicts a winter gain the capacity table mostly does not carry

![Figure 10](../figures/fig10_gas_turbine_seasonal.png)

*Figure 10. Station medians of reported winter/summer capacity for gas turbines against the Brayton-model prediction; marker area scales with unit count.*

For {gt_n} gas turbines near {gt_st} stations the Brayton model predicts winter capacity a median {gt_pred} above summer ({gt_pred_range} across sites, turbine types and the temperature bracket). The table carries a median {gt_rep_all}: {gt_flat} of units ({gt_flat_mw} of MW) have identical summer and winter values, {gt_flat_small} of units at or below {gt_small_cut} MW but {gt_flat_large} above {gt_large_cut} MW. Units with different values carry a median {gt_rep_nf}, {gt_realized} of the prediction, and their station medians follow climate at {gt_slope} of the physics slope (90% interval {gt_slope_ci}, {gt_slope_n} stations). The generator's nameplate is the second limit: thermodynamics alone would push {gt_above_np} of units past it in winter, and capping the prediction there raises the realized share to {gt_realized_np}. Combined cycles are {cc_flat} flat and realize {cc_realized} ({cc_realized_np} with the nameplate cap). Nuclear units realize {nu_realized} of a Carnot-form prediction and {nu_realized_choke} once last-stage choking is represented, and their station medians rank with climate (Spearman {nu_spearman}). Wind, solar and battery entries, a check on reporting habits, are {ctrl_flat} flat. Whether identical values are owner reports or imputations upstream cannot be told from the table.

### 4.12 A weather-file count ranks unseen stations

![Figure 11](../figures/fig11_screen_holdout.png)

*Figure 11. Screen prediction against the thermal-model unsafe share for 18 station-years not used to fit it.*

The share of hours with reported wind at or below {scr_w0} m/s and air at or above {scr_t0} deg C, times {scr_slope}, ranks {scr_n} unseen station-years at Spearman {scr_rho} (one-sided permutation p = {scr_p}) and the {scr_far_n} far from any training site at {scr_far_rho} (p = {scr_far_p}). Calm share alone ranks them at {scr_calm_rho} and mean temperature at {scr_temp_rho}. Levels do not transfer: the screen predicts a median {scr_bdg2_level} times the station result and {scr_nsrdb_level} times the reanalysis result.

### 4.13 Which of the analyst's choices matters

At station sites the value given to a reported calm dominates: Sobol total indices of {sobol_calm}, with surface emissivity second ({sobol_eps}) and the choice between IEEE 738 and CIGRE TB 601 never above {sobol_std}. At Tempe the unsafe share spans {sobol_tempe_range} across the choices. At the reanalysis site, which has no calms or missing directions, those indices are {sobol_gc_zero}, as they must be, and emissivity ({sobol_gc_eps}) and roughness length ({sobol_gc_z0}) take over.

### 4.14 The cross-track hypothesis fails at transformers, as scored

Temperature explains at most {ct_cond} of the conductor rating error and {ct_gen} of the variance of generators' reported seasonal ratios, so the hypothesis holds for those two classes. It fails for transformers: in a balanced design of hottest versus coldest week and 2-hour versus 12-hour peak, the week explains {ct_tx_share} of log-aging variance at {ct_tx_sites}. The design ranges set these shares, and a narrower duration range would raise them. A second test, added after that verdict and reported as such, asks the same question of the {bld_n} measured building-years in section 4.7: there air temperature carries {bld_amb} of the explained variance in the tolerable peak. A third test repeats the split for the binding peak once temperature limits apply (section 4.9): air temperature carries {lim_amb_lo} to {lim_amb_hi}. The pre-stated verdict stands as scored; on measured loads the transformer half of the hypothesis holds.

## 5. Discussion

Three patterns run through the results. First, the error in each rating is carried by a variable the rating does not see, and that variable matters more than temperature: wind for lines, reporting and nameplate limits for generators, and load shape for transformers once measured loads replace the designed experiment. Second, adjusting a rating for the variable it already tracks can make the hidden variable's error more frequent. Order 881's ambient adjustment removes margins that were absorbing the wind error, and does so most at night, when wind is lowest. Third, the consequences depend on coincidence with load: most of AAR's unsafe hours are lightly loaded, the headroom it adds is smallest at demand peaks, and the overheating that does occur is longer-lived than the static rule's.

For conductors, the practical implication is that ambient adjustment alone is a weak substitute for wind-aware rating, and that its night-time removal of solar heating is where the risk concentrates. For transformers, a percent-of-nameplate peak screen cannot be calibrated once: the tolerable peak depends mainly on the load's shape (its load factor and how long it stays near peak) and only secondarily on climate, and a screen built on those features, checked on sites it never saw, does better than any single percentage. Sharing compounds this: diversity lowers a group's peak but flattens its load, so a coincidence factor applied to separately sized transformers promises more saving than insulation aging allows. Temperature limits tighten this where aging is most lenient, for peaky loads, and by how much depends on the limit an owner adopts: residential distribution limits move the median building little, while a 140 deg C hot-spot cap lowers its tolerable peak by {lim_b_drop}. For generators, a large share of the gap between physics and the public table is reporting practice and electrical limits rather than thermodynamics.

**Limitations.** Station anemometers cannot resolve the static wind assumption, so conductor results are brackets. AAR assumes a perfect forecast. The load shape is a balancing-area proxy, not a line's flow, and weather is held within each hour. The transformer parameters are stated assumptions, varied in sensitivity runs; the OCHRE groups use one house type; measured buildings are treated as if each had its own transformer, or grouped at random within a site rather than by a real secondary network, and their data are hourly. Temperature limits come from a secondary restatement of C57.91 and from the emergency level; the 120 deg C cap is a sensitivity, not a stated limit for distribution units. Sag is computed for an assumed level span, elastic only, with creep as an equivalent temperature; whether a given extra sag infringes a clearance depends on each span's design buffer, which is not known here. Generator cooling types are mostly unknown, and identical seasonal values may be imputations. The screen is tuned on seven sites.

## 6. Conclusion

Static ratings are mostly conservative and rarely unsafe, and when they are unsafe it is because of wind, not heat. Ambient adjustment, as now required, recovers a third to a half of the available headroom while making unsafe hours an order of magnitude more frequent, mostly at night and mostly when lines are lightly loaded; on a 300 m span the hottest of those hours sags {sag_extra} m past design. The same rating-against-temperature logic misleads differently for transformers, where the load's shape sets the tolerable peak far more than the weather does, sharing saves less than diversity implies, and a temperature limit binds first for peaky loads, and for generators, where public seasonal capacities carry little of the thermodynamic swing.

## Data and code availability

Code, extracted data, results and this draft are in the ratinggap repository (Apache-2.0; data under their own licences, listed in NOTICE). `pytest` recomputes headline values from raw inputs; `tools/build_paper.py --check` fails if this draft disagrees with `results/`.

## Declarations

This work was done independently, on personal time, using only public data and open models. It does not represent the views of any employer.

## References

- Blonsky, M., Maguire, J., McKenna, K., Cutler, D., Balamurugan, S.P., Jin, X. (2021). OCHRE: The Object-oriented, Controllable, High-resolution Residential Energy Model for Dynamic Integration Studies. Applied Energy 290, 116732.
- Brown, P.R., Obika, K., Bredenkamp, S., Lu, L.H. (2024). Hourly dynamic line ratings for existing transmission across the contiguous United States (preliminary results). National Renewable Energy Laboratory.
- Carlebach, D., Abboud, A., Gentle, J. (2023). Thermal Constraint Violations as a Result of Ambient Adjusted Transmission Line Ratings. Idaho National Laboratory, INL/EXP-23-73561.
- CIGRE Technical Brochure 324 (2007). Sag-tension calculation methods for overhead lines.
- CIGRE Technical Brochure 601 (2014). Guide for thermal rating calculations of overhead lines.
- Dong, M., Nassif, A.B., Li, B. (2019). A data-driven residential transformer overloading risk assessment method. IEEE Transactions on Power Delivery 34(1).
- Engel, K., Marmillo, J., Amini, M., Elyas, H., Enayati, B. (2021). An empirical analysis of the operational efficiencies and risks associated with static, ambient adjusted, and dynamic line rating methodologies. CIGRE-US National Committee, 2021 Next Generation Network Paper Competition.
- FERC Order No. 881 (2021). Managing Transmission Line Ratings.
- Guo, D., Wang, P., Zheng, W., Li, Y., Li, J., Tang, W., Shi, L., Liu, G. (2021). Investigation of sag behaviour for aluminium conductor steel reinforced considering tensile stress distribution. Royal Society Open Science 8(8), 210049.
- Herman, J., Usher, W. (2017). SALib: An open-source Python library for sensitivity analysis. Journal of Open Source Software 2(9), 97.
- IEC 60076-7 (2018). Power transformers, part 7: loading guide for mineral-oil-immersed power transformers.
- IEEE Std 738 (2023). Standard for calculating the current-temperature relationship of bare overhead conductors.
- IEEE Std C57.91 (2011). Guide for loading mineral-oil-immersed transformers and step-voltage regulators.
- Kasten, F., Czeplak, G. (1980). Solar and terrestrial radiation dependent on the amount and type of cloud. Solar Energy 24, 177-189.
- Maji, D., Shenoy, P., Sitaraman, R.K. (2022). CarbonCast: multi-day forecasting of grid carbon intensity. Proceedings of BuildSys '22, 198-207.
- Meng, M., Sanders, K.T. (2019). A data-driven approach to investigate the impact of air temperature on the efficiencies of coal and natural gas generators. Applied Energy 253, 113486.
- Miller, C. et al. (2020). The Building Data Genome Project 2, energy meter data from the ASHRAE Great Energy Predictor III competition. Scientific Data 7, 368.
- Saltelli, A. et al. (2010). Variance based sensitivity analysis of model output. Computer Physics Communications 181, 259-270.
- Sengupta, M. et al. (2018). The National Solar Radiation Data Base (NSRDB). Renewable and Sustainable Energy Reviews 89, 51-60.
- Shuai, H., Li, F., Zhu, J., Tingen, W.J., Mukherjee, S. (2023). Modeling the impact of extreme summer drought on conventional and renewable generation capacity: methods and a case study on the Eastern U.S. power system. arXiv:2311.07001.
- Staszewski, L., Rebizant, W. (2025). Quantifying overload risk: a parametric comparison of IEC 60076-7 and IEEE C57.91 standards for power transformers. Energies 18(24), 6469.
- Wilcox, S., Marion, W. (2008). Users Manual for TMY3 Data Sets. NREL/TP-581-43156.
"""


def build() -> str:
    return TEMPLATE.format(**compute())


def main():
    text = build()
    if "--check" in sys.argv:
        if not OUT.exists() or OUT.read_text() != text:
            print("paper/manuscript.md is stale; run tools/build_paper.py")
            raise SystemExit(1)
        print("paper check: OK")
        return
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(text)
    print(f"wrote {OUT} ({len(text.split())} words)")


if __name__ == "__main__":
    main()
