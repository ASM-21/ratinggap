"""Session 4: generator seasonal capacity (track 5) and the cross-track hypothesis."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ratinggap import generation as g

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results"
K0 = g.K0


# ---------- physics invariants ----------

@pytest.mark.parametrize("gt", [g.FRAME, g.AERO, g.FRAME_FIXED_PI])
def test_gas_turbine_is_one_at_iso_and_falls_with_heat(gt):
    assert float(g.gas_turbine_power(gt, g.T_ISO)) == pytest.approx(1.0)
    p = g.gas_turbine_power(gt, K0 + np.arange(-20, 46, 1.0))
    assert np.all(np.diff(p) < 0)
    slope = float(g.gas_turbine_power(gt, K0 + 16) - g.gas_turbine_power(gt, K0 + 14)) / 2
    assert -0.009 < slope < -0.005  # 0.5 to 0.9 % per K, the usual textbook band


def test_combined_cycle_steam_share_and_identity():
    m, far, w_c, w_t, t4 = g._gt_state(g.FRAME, g.T_ISO)
    p_gt = m * ((1 + far) * w_t - w_c)
    tc = K0 + 40.0
    total = g.combined_cycle_power(g.FRAME, g.T_ISO, tc, tc) * 1.0
    assert total == pytest.approx(1.0)
    f = g._steam_carnot_fraction(g.FRAME, tc)
    q = m * (1 + far) * g.CP_GAS * (t4 - g.T_STACK)
    p_st = q * f * (1 - tc / g._log_mean(t4, g.T_STACK))
    assert p_st / (p_st + p_gt) == pytest.approx(1 / 3)
    assert 0 < f < 1


def test_ratios_are_one_when_seasons_match():
    for t in (-10.0, 15.0, 35.0):
        assert float(g.gas_turbine_power(g.FRAME, K0 + t) / g.gas_turbine_power(g.FRAME, K0 + t)) == 1.0
        tc = g.condenser_temp_k("wet_tower", t, t - 5, t)
        assert float(g.steam_power(tc, g.TM_FOSSIL_K) / g.steam_power(tc, g.TM_FOSSIL_K)) == 1.0


def test_condenser_rules():
    assert float(g.condenser_temp_k("wet_tower", 30, 20, 25)) == pytest.approx(K0 + 35)
    assert float(g.condenser_temp_k("dry", 30, 20, 25)) == pytest.approx(K0 + 55)
    assert float(g.condenser_temp_k("once_through", 30, 20, -5)) == pytest.approx(K0 + 14)
    with pytest.raises(ValueError):
        g.condenser_temp_k("pond", 30, 20, 25)
    assert g.steam_power(K0 + 20, g.TM_NUCLEAR_K) > g.steam_power(K0 + 40, g.TM_NUCLEAR_K)


# ---------- data integrity ----------

def test_units_file_matches_source_record_and_rule():
    src = (ROOT / "data" / "generators" / "SOURCE.txt").read_text()
    sha = hashlib.sha256((ROOT / "data" / "generators" / "units.csv.gz").read_bytes()).hexdigest()
    assert sha in src
    u = pd.read_csv(ROOT / "data" / "generators" / "units.csv.gz")
    assert "PA" not in set(u.state)
    assert "plant_name" not in u.columns
    assert u.unit_key.is_unique


def test_climate_stations():
    c = pd.read_csv(ROOT / "data" / "climate" / "tmy3_seasons.csv")
    assert len(c) == 32 and "PA" not in set(c.state)
    assert (c.t_s_hot >= c.t_s_typ).all() and (c.t_w_cold <= c.t_w_typ).all()
    assert (c.twb_s_typ <= c.t_s_typ).all()


# ---------- pinned results ----------

def test_generation_pinned():
    h = json.loads((RES / "generation_headline.json").read_text())["groups"]
    gt = h["gas_turbine"]
    assert gt["n_units"] > 1000 and gt["n_stations"] >= 30
    assert 0.4 < gt["flat_share"] < 0.55 and gt["flat_share_mw"] < 0.25
    assert gt["predicted_median_primary"] > gt["reported_median_nonflat"] > gt["reported_median_all"] > 1.0
    assert gt["realized_share_vs_nameplate_capped_nonflat_median"] > gt["realized_share_of_predicted_uplift_nonflat_median"]
    assert gt["station_fit_nonflat_units"]["ci90"][0] > 0  # unflat turbines do track climate
    sizes = list(gt["flat_share_by_size_quartile"].values())
    assert sizes[0] > 0.9 and sizes[-1] < 0.2  # flat reporting is a small-unit habit
    for k in ("control_wind", "control_solar", "control_battery"):
        assert h[k]["flat_share"] > 0.9
    for k in ("gas_turbine", "combined_cycle", "fossil_steam"):
        assert h[k]["unit_r2_temperature_only"] < 0.05
    nu = h["nuclear"]
    assert nu["realized_share_vs_choke_floor_nonflat_median"] > nu["realized_share_of_predicted_uplift_nonflat_median"]


def test_station_medians_not_units_carry_the_climate_test():
    u = pd.read_csv(RES / "generation_units.csv.gz")
    d = u[u.group == "gas_turbine"]
    assert d.groupby("station").pred.nunique().max() == 1  # predictions vary only by station


def test_cross_track_verdict():
    c = json.loads((RES / "cross_track.json").read_text())
    assert c["verdict_by_asset"]["conductors"] and c["verdict_by_asset"]["generators"]
    assert not c["verdict_by_asset"]["transformers"]  # the pre-stated hypothesis fails here, and the README says so
    assert c["verdict"] == "fails"


# ---------- conductor thermal inertia ----------

def test_blocks_merge_and_pad():
    from ratinggap import transient as tr
    ex = np.zeros(20, bool)
    ex[[3, 4, 6, 15]] = True
    assert tr.blocks(ex) == [(2, 9), (14, 18)]
    assert tr.blocks(np.zeros(5, bool)) == []


def test_drake_heat_capacity_from_geometry():
    from ratinggap.assets import DRAKE_HEAT_CAPACITY as hc
    total = hc.aluminium_kg_per_m + hc.steel_kg_per_m
    assert 1.55 < total < 1.70  # 26/7 Drake weighs about 1.63 kg/m
    assert 1150 < hc.per_metre(20.0) < 1350 and hc.per_metre(75.0) > hc.per_metre(20.0)


def _houston_hours(n, start=4000):
    from ratinggap import physics, weather
    from ratinggap.assets import DRAKE
    from ratinggap.static_error import _hourly_inputs
    site = {s.site_id: s for s in weather.load_manifest(which=None)}["houston"]
    meta, df = weather.load_site(site)
    span = physics.make_span(DRAKE, 0.5, 0.5, meta["latitude"], meta["longitude"], meta["elevation_m"], 0.0)
    wind, wdir = _hourly_inputs(df, span, 0.0, "perpendicular")
    sl = slice(start, start + n)
    return span, df.time_utc.to_numpy()[sl], df.ambient_c.to_numpy(float)[sl], wind[sl], wdir[sl], df.ghi_wm2.to_numpy(float)[sl]


def test_transient_converges_to_steady_state_and_respects_heat_capacity():
    from ratinggap import physics, transient as tr
    from ratinggap.assets import DRAKE_HEAT_CAPACITY as hc
    span, t, amb, w, d, ghi = _houston_hours(1)
    t, amb, w, d, ghi = (np.repeat(x, 6) for x in (t, amb, w, d, ghi))  # one hour's weather held for six hours
    m = physics.thermal_model(span, t[:1], amb[:1], w[:1], d[:1], ghi_wm2=ghi[:1])
    ss = float(np.asarray(m.compute_conductor_temperature(np.array([1200.0]), min_temperature=amb[:1],
                                                           max_temperature=500, tolerance=0.01))[0])
    r = tr.simulate_block(span, t, amb, w, d, ghi, np.full((6, 2), 1200.0), [amb[0], amb[0]], hc, [1.0, 3.0], 500.0)
    assert r["peak_c"][0] == pytest.approx(ss, abs=0.2)       # settles on the steady state
    assert r["peak_c"][1] <= r["peak_c"][0] + 1e-9            # more heat capacity never runs hotter from cold


def test_transient_pinned():
    p = RES / "transient_headline.json"
    if not p.exists():
        pytest.skip("run scripts/run_transient.py")
    h = json.loads(p.read_text())
    for k in ("pessimistic_static", "pessimistic_aar"):
        lo, hi = h[k]["degree_hours_ratio"]
        assert hi <= 1.0  # inertia only trims overheating when weather and current are held per hour
        assert h[k]["peak_c_transient_max"] <= h[k]["peak_c_steady_max"] + 0.5


# ---------- session 5: transformer aging under simulated homes ----------

def test_feeder_months_and_flat_load_identity():
    from ratinggap import feeder_aging as fa
    m = fa.months()
    assert len(m) == 365 * 96 and m[0] == 1 and m[31 * 96 - 1] == 1 and m[31 * 96] == 2 and m[-1] == 12
    flat = np.full(365 * 96, 10.0)
    hot = np.full(365 * 96, 30.0)
    assert fa.aging(flat, hot, 1.0)["annual_equivalent_aging"] == pytest.approx(1.0, abs=1e-6)
    assert fa.equal_life_peak(flat, hot) == pytest.approx(1.0, abs=1e-6)  # rated load at 30 C is normal life
    cold = np.full(365 * 96, 0.0)
    assert fa.equal_life_peak(flat, cold) > 1.2


def test_feeder_aging_monotone_in_peak():
    from ratinggap import feeder_aging as fa
    rng = np.random.default_rng(0)
    load = 5 + 3 * np.sin(np.arange(365 * 96) / 96 * 2 * np.pi) + rng.uniform(0, 1, 365 * 96)
    amb = 20 + 10 * np.sin(np.arange(365 * 96) / (365 * 96) * 2 * np.pi)
    a = [fa.aging(load, amb, p)["annual_equivalent_aging"] for p in (0.8, 1.0, 1.2, 1.4)]
    assert all(np.diff(a) > 0)
    assert fa.peak_duration_hours(np.r_[np.zeros(10), np.ones(8), np.zeros(10)]) == 2.0


def test_feeder_pinned():
    p = RES / "feeder_aging.json"
    if not p.exists():
        pytest.skip("run scripts/run_feeder_aging.py")
    h = json.loads(p.read_text())
    d = pd.DataFrame(h["groups"])
    assert len(d) == 18
    assert h["unmet_c_hours_max"] < 50  # the simulated homes hold their setpoints
    lo, hi = h["iec_aging_at_p_star_range"]
    assert 0.5 < lo and hi < 2.0
    assert h["p_star_range"][0] > 1.2  # these loads tolerate peaks well above nameplate
    duluth = h["gas_to_heat_pump"]["duluth"]
    assert duluth["needed_ratio"] > duluth["peak_ratio"]  # long cold-weather peaks: the screen understates
    for k, v in h["heat_pump_to_heat_pump_ev"].items():
        if v["peak_ratio"] > 1.2:
            assert v["needed_ratio"] < v["peak_ratio"], k  # short charging peaks: the screen overstates
    d["chk"] = d.peak_kva_per_home / d.p_star
    assert np.allclose(d.chk, d.kva_per_home_normal_life, atol=2e-3)


def test_paper_matches_results_and_figures_have_data():
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    import build_paper
    assert (ROOT / "paper" / "manuscript.md").read_text() == build_paper.build()
    for f in (ROOT / "figures").glob("fig*.png"):
        assert (ROOT / "figures" / f"{f.stem}_data.csv").exists(), f.name


# ---------- session 6: measured building loads ----------

def test_vectorized_solver_identities_and_scalar_agreement():
    from ratinggap import building_aging as ba
    from ratinggap import feeder_aging as fa
    T = 8760
    shape = np.ones((T, 2))
    amb = np.column_stack([np.full(T, 30.0), np.full(T, 0.0)])
    p = ba.equal_life_peak(shape, amb, 60.0)
    assert p[0] == pytest.approx(1.0, abs=1e-6) and p[1] > 1.2
    rng = np.random.default_rng(1)
    load = 5 + 3 * np.sin(np.arange(365 * 96) / 96 * 2 * np.pi) + rng.uniform(0, 1, 365 * 96)
    a = 15 + 10 * np.sin(np.arange(365 * 96) / (365 * 96) * 2 * np.pi)
    vec = ba.equal_life_peak((load / load.max())[:, None], a[:, None], 15.0)[0]
    assert vec == pytest.approx(fa.equal_life_peak(load, a), rel=1e-6)
    assert ba.longest_run_hours(np.array([[0.0], [0.9], [0.95], [0.5]]), 0.8, 60.0)[0] == 2.0
    assert ba.to_hourly(np.arange(8.0), 4).tolist() == [1.5, 5.5]


def test_building_sample_recomputes():
    from ratinggap import building_aging as ba
    z = np.load(ROOT / "data" / "bdg2_meters" / "sample.npz")
    for year in (2016, 2017):
        shape, amb = z[f"{year}_shape"].astype(float), z[f"{year}_ambient"].astype(float)
        assert np.allclose(shape.max(axis=0), 1.0, atol=1e-6)
        p = ba.equal_life_peak(shape, amb, 60.0)
        assert np.allclose(p, z[f"{year}_p_star"], rtol=2e-4)  # float32 storage of the inputs


def test_building_results_pinned():
    h = json.loads((RES / "building_aging.json").read_text())
    assert h["n_building_years"] > 1000 and h["n_sites"] == 13
    assert not set(h["sites"]) & {"Rat", "Peacock"}
    assert h["ambient_share_of_explained_variance"] < 0.5 < h["shape_share_of_explained_variance"]
    assert h["loso_mae"] < h["constant_mae"] and h["loso_within_10pct"] > h["constant_within_10pct"]
    assert h["ochre_transfer"]["spearman"] > 0.7
    lo, hi = h["hourly_over_15min_needed_nameplate"]
    assert 0.97 < lo and hi < 1.03
    d = pd.read_csv(RES / "building_aging.csv")
    assert d.groupby(["building_id", "year"]).size().max() == 1
    c = json.loads((RES / "cross_track.json").read_text())
    assert c["verdict"] == "fails" and c["transformers_measured_retest"]["below_half"]


# ---------- session 7: buildings sharing one transformer ----------

def test_sharing_terms_identity_and_limits():
    from ratinggap import building_aging as ba
    rng = np.random.default_rng(7)
    peaks, p_ind = rng.uniform(1, 9, (5, 40)), rng.uniform(1.2, 2.4, (5, 40))
    gpeak, pg = rng.uniform(0.7, 1.0, 40) * peaks.sum(axis=0), rng.uniform(1.2, 2.4, 40)
    cf, h, saving = ba.sharing_terms(peaks, p_ind, gpeak, pg)
    assert np.allclose(saving, cf * h / pg)
    assert np.all((h >= p_ind.min(axis=0) - 1e-12) & (h <= p_ind.max(axis=0) + 1e-12))
    # identical members: no coincidence saving, and the group tolerates what each member does
    same = np.full((4, 1), 1.7)
    cf, h, saving = ba.sharing_terms(np.ones((4, 1)), same, np.array([4.0]), np.array([1.7]))
    assert cf[0] == 1.0 and h[0] == pytest.approx(1.7) and saving[0] == pytest.approx(1.0)


def test_group_sample_recomputes():
    from ratinggap import building_aging as ba
    z = np.load(ROOT / "data" / "bdg2_meters" / "groups_sample.npz")
    tags = sorted({k.split("|")[0] for k in z.files})
    assert len(tags) == 8
    d = pd.read_csv(RES / "building_groups.csv", dtype={"k": str})
    d = d[d.variant == "equal_peak"]
    p = {}
    for year in ("2016", "2017"):  # 2016 has 8,784 hours
        ty = [t for t in tags if t.startswith(year)]
        shape = np.column_stack([z[f"{t}|shape"].astype(float) for t in ty])
        amb = np.column_stack([z[f"{t}|ambient"].astype(float) for t in ty])
        p.update(zip(ty, ba.equal_life_peak(shape, amb, 60.0)))
    for t, pj in p.items():
        assert pj == pytest.approx(float(z[f"{t}|p_star_group"]), rel=2e-4)  # float32 storage of the inputs
        year, site, k, draw = t.split("_")
        row = d[(d.year == int(year)) & (d.site == site) & (d.k == k) & (d.draw == int(draw))]
        assert len(row) == 1 and float(row.p_star_group.iloc[0]) == pytest.approx(pj, rel=2e-4)


def test_building_groups_pinned():
    h = json.loads((RES / "building_groups.json").read_text())
    d = pd.read_csv(RES / "building_groups.csv", dtype={"k": str})
    assert np.allclose(d.saving, d.cf * d.h / d.p_star_group, rtol=1e-4)
    assert np.allclose(d.coincidence_sizing_error, d.p_star_group / d.h - 1, atol=1e-5)
    assert (d.cf <= 1 + 1e-9).all() and (d[d.variant == "equal_peak"].cf >= 1 / d[d.variant == "equal_peak"].n_members - 1e-9).all()
    e = h["equal_peak"]
    meds = [e[str(k)]["headroom_ratio"]["median"] for k in h["ks"]]
    assert all(m > 1 for m in meds) and np.all(np.diff(meds) > 0)
    fixed = list(h["headroom_ratio_median_by_k_fixed_site_years"].values())
    assert np.all(np.diff(fixed) > 0)  # the rise is not a change in site mix
    assert e["8"]["saving"]["median"] > e["8"]["cf"]["median"]
    lo, hi = h["k8_bootstrap_95ci"]["coincidence_sizing_error"]
    assert lo < hi < 0
    assert h["screen_on_groups"]["spearman"] > 0.7
    sc = h["prediction_scoring"]
    assert not sc.pop("2_falsified_k8_headroom_ratio_below_1_02") and all(sc.values())
    notes = (ROOT / "notes" / "predictions.md").read_text()
    assert "## Session 7" in notes and "### Result" in notes


# ---------- session 8: which limit binds, aging or temperature ----------

def test_limit_peak_matches_steady_state():
    """A flat load at constant air reaches steady state, where the limit peak has a closed form."""
    from ratinggap import building_aging as ba
    from ratinggap import transformer as tx
    sp = tx.DISTRIBUTION_65C
    T = 24 * 60  # a day of minutes, far longer than the oil time constant
    shape, amb = np.ones((T, 1)), np.full((T, 1), 30.0)

    def brentq(f, lo, hi):  # plain bisection; scipy is not a dependency
        for _ in range(200):
            mid = 0.5 * (lo + hi)
            lo, hi = (mid, hi) if f(mid) < 0 else (lo, mid)
        return 0.5 * (lo + hi)

    def top_oil(k):
        return 30.0 + sp.top_oil_rise_rated_k * ((k ** 2 * sp.loss_ratio_r + 1) / (sp.loss_ratio_r + 1)) ** sp.n
    k_to = brentq(lambda k: top_oil(k) - 120.0, 0.5, 4.0)
    k_hs = brentq(lambda k: top_oil(k) + sp.hot_spot_gradient_rated_k * k ** (2 * sp.m) - 140.0, 0.5, 4.0)
    assert ba.limit_peak(shape, amb, 1.0, top_oil_c=120.0)[0] == pytest.approx(k_to, rel=1e-6)
    assert ba.limit_peak(shape, amb, 1.0, hot_spot_c=140.0)[0] == pytest.approx(k_hs, rel=1e-6)
    p = [ba.limit_peak(shape, amb, 1.0, hot_spot_c=c)[0] for c in (120.0, 140.0, 200.0)]
    assert p[0] < p[1] < p[2]


def test_limits_sample_recomputes():
    from ratinggap import building_aging as ba
    z = np.load(ROOT / "data" / "bdg2_meters" / "sample.npz")
    d = pd.read_csv(RES / "limits_buildings.csv").set_index(["year", "building_id"])
    for year in (2016, 2017):
        ids = z[f"{year}_ids"]
        sh, am = z[f"{year}_shape"].astype(float), z[f"{year}_ambient"].astype(float)
        got = ba.limit_peak(sh, am, 60.0, top_oil_c=120.0)
        want = d.loc[[(year, i) for i in ids], "p_top_oil_120"].to_numpy()
        assert np.allclose(got, want, rtol=2e-4)  # float32 storage of the inputs


def test_limits_pinned():
    lm = json.loads((RES / "limits.json").read_text())
    d = pd.read_csv(RES / "limits_buildings.csv")
    for scen, lims in lm["scenarios"].items():
        cols = ["p_star"] + [f"p_{x}" for x in lims]
        assert np.allclose(d[f"p_bind_{scen}"], d[cols].min(axis=1))
        assert (d[f"p_bind_{scen}"] <= d.p_star + 1e-9).all()
    assert (d.p_hot_spot_120 < d.p_hot_spot_140).all() and (d.p_hot_spot_140 < d.p_hot_spot_200).all()
    b = lm["buildings"]
    assert b["a_distribution"]["share_temperature_binds"] < 0.5 < b["b_hot_spot_140"]["share_temperature_binds"]
    sc = lm["prediction_scoring"]
    assert sc["1_falsified_a_binds_in_fewer_than_half"] and not sc["1_a_temperature_binds_more_than_half"]
    assert sc["2_ambient_share_above_aging_only"] and sc["2_ambient_share_below_half"] and sc["3_k8_undersize_2_to_10pct"]
    ph = lm["post_hoc_a_distribution"]["share_temperature_binds_by_load_factor_third"]
    assert ph["low"] > ph["mid"] > ph["high"]
    ct = json.loads((RES / "cross_track.json").read_text())
    assert ct["verdict"] == "fails" and ct["transformers_measured_retest_temperature_limits"]["below_half"]
    notes = (ROOT / "notes" / "predictions.md").read_text()
    assert "## Session 8" in notes and notes.count("### Result") >= 2


# ---------- session 9: sag ----------

def _analytic_slope(sp, t, ea, alpha):
    """d(sag)/dT from the linearised state-change equation of a parabolic span."""
    h = sp.tension_n(t)[0]
    w, s, l0 = sp.weight_n_per_m, sp.span_m, sp.zero_stress_length_m
    dh_dt = -ea * alpha / (1.0 + ea * w ** 2 * s ** 3 / (12.0 * h ** 3 * l0))
    return -(w * s ** 2 / (8.0 * h ** 2)) * dh_dt


def test_sag_model_mechanics():
    from dataclasses import replace
    from ratinggap.sag import DRAKE_SPAN as sp
    assert sp.tension_n(sp.t_ref_c)[0] == pytest.approx(sp.everyday_tension_n, rel=1e-9)
    assert sp.ea_n / (sp.area_al_m2 + sp.area_st_m2) / 1e9 == pytest.approx(74.0, rel=0.02)  # IEEE tutorial, about 74 GPa
    knee = sp.knee_point_c()
    # below the knee both materials carry load; above it only the steel does
    for t, ea, alpha in ((40.0, sp.ea_n, sp.composite_alpha), (knee + 20.0, sp.e_st_pa * sp.area_st_m2, sp.alpha_st)):
        fd = (sp.sag_m(t + 0.01)[0] - sp.sag_m(t - 0.01)[0]) / 0.02
        assert fd == pytest.approx(_analytic_slope(sp, t, ea, alpha), rel=2e-3)
    assert np.allclose(sp.sag_m([20.0, 75.0, knee - 1.0]), sp.sag_m([20.0, 75.0, knee - 1.0], knee=False))
    crept = [replace(sp, creep_equiv_c=c) for c in (15.0, 25.0)]
    assert sp.sag_m(75.0)[0] < crept[0].sag_m(75.0)[0] < crept[1].sag_m(75.0)[0]
    assert knee > crept[0].knee_point_c() > crept[1].knee_point_c()
    # creep is aluminium elongation, so once the aluminium is slack it no longer matters
    assert np.allclose([c.sag_m(knee + 10.0)[0] for c in crept], sp.sag_m(knee + 10.0)[0], rtol=1e-6)


def test_sag_results_pinned():
    s = json.loads((RES / "sag.json").read_text())
    d = pd.read_csv(RES / "sag_by_case.csv", dtype={"year": str})
    ref = pd.read_csv(RES / "consequence_by_case.csv", dtype={"year": str})
    k = ["site_id", "year", "bracket", "peak_multiple", "rule"]
    m = d.merge(ref[k + ["exceed_hours_per_line_year", "degree_hours_per_line_year"]], on=k, suffixes=("", "_ref"))
    assert len(m) == len(d) == len(ref)
    assert np.allclose(m.exceed_hours_per_line_year, m.exceed_hours_per_line_year_ref, rtol=1e-5, atol=1e-5)
    assert np.allclose(m.degree_hours_per_line_year, m.degree_hours_per_line_year_ref, rtol=1e-5, atol=1e-5)
    assert (d.filter(like="metre_hours").to_numpy() >= 0).all()
    assert s["worst_clean_hour"]["temp_c"] == pytest.approx(100.6, abs=0.05)
    assert s["knee_point_c"]["main"] > s["worst_clean_hour"]["temp_c"] > s["knee_point_c"]["creep_25c"]
    sc = s["prediction_scoring"]
    assert not sc.pop("3_falsified_below_0_90") and all(sc.values())
    notes = (ROOT / "notes" / "predictions.md").read_text()
    assert "## Session 9" in notes and notes.count("### Result") >= 3
