"""Session 3: AAR, consequence under load, transformer aging, out-of-sample screen, and pinned results."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ratinggap import aar, consequence, load_shape, physics, screen, weather
from ratinggap import static_error as se
from ratinggap import transformer as tx
from ratinggap import transformer_experiment as te
from ratinggap.assets import DRAKE

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results"


def _site(sid="phoenix"):
    return weather.load_site({s.site_id: s for s in weather.load_manifest(which=None)}[sid])


# ---------- Track 4: AAR ----------

def test_aar_equals_static_at_40c_with_sun_up():
    meta, df = _site()
    hot_day = df[(df.ambient_c.round(1) == 40.0)]
    sun = physics.sin_solar_altitude(meta["latitude"], meta["longitude"], hot_day.time_utc.to_numpy()) > 0
    if not sun.any():
        pytest.skip("no 40.0 C daylight hour in this file")
    lines = aar.evaluate(meta, hot_day[sun].head(3).reset_index(drop=True), se.Case(DRAKE, 0.5, 0.5, 75.0, 0.0), 0.0)
    assert lines.aar.to_numpy() == pytest.approx(lines.slr.to_numpy(), rel=2e-4)


def test_aar_night_above_day_at_same_ambient():
    meta, df = _site()
    lines = aar.evaluate(meta, df.head(48), se.Case(DRAKE, 0.5, 0.5, 75.0, 0.0), 0.0)
    span = physics.make_span(DRAKE, 0.5, 0.5, meta["latitude"], meta["longitude"], meta["elevation_m"], 0.0)
    t = df.time_utc.to_numpy()[:2]
    amb = np.array([25.0, 25.0])
    perp = np.full(2, span.conductor_azimuth + np.pi / 2)
    w = np.full(2, physics.STATIC_WIND_MS)
    night = physics.ampacity(span, t, amb, w, perp, 75.0, fixed_intensity_wm2=np.zeros(2))
    day = physics.ampacity(span, t, amb, w, perp, 75.0, fixed_intensity_wm2=np.full(2, 1000.0))
    assert np.all(night > day)
    assert set(lines.columns) >= {"slr", "aar", "dlr", "sun_up", "calm"}


def test_aar_summary_identities():
    lines = pd.DataFrame({"slr": [100.0] * 4, "aar": [110.0, 120.0, 100.0, 130.0], "dlr": [150.0, 110.0, 90.0, 140.0],
                          "sun_up": [True, False, True, False], "calm": [False, True, True, False]})
    s = aar.summarize(lines)
    assert s["aar_unsafe_share"] == pytest.approx(0.5)           # hours 2 and 3
    assert s["static_unsafe_share"] == pytest.approx(0.25)        # hour 3
    assert s["night_share_of_aar_unsafe"] == pytest.approx(0.5)
    assert s["nominal_capture"] == pytest.approx(15.0 / 22.5)
    assert s["safe_capture"] == pytest.approx(((110 + 110 + 90 + 130) / 4 - 100) / 22.5)


def test_aar_pinned():
    h = json.loads((RES / "aar_headline.json").read_text())
    assert set(h["flagged"]) == {"austin_tx_2016", "austin_tx_2017"}
    assert h["night_share_of_aar_unsafe_median"] > h["night_share_of_hours_median"]
    for src, v in h["by_source"].items():
        assert v["aar_unsafe_pessimistic"][0] > v["static_unsafe_pessimistic"][1], src
    assert h["aar_over_static_unsafe_ratio_range_pessimistic"][0] > 1


# ---------- Consequence layer ----------

def test_load_fraction_peaks_at_one():
    m = load_shape.fit("FPL")
    meta, df = _site("orlando")
    f = load_shape.load_fraction(m, df.time_utc.to_numpy(), df.ambient_c.to_numpy())
    assert f.max() == pytest.approx(1.0) and f.min() > 0
    hot = df.ambient_c.to_numpy() > np.quantile(df.ambient_c, 0.95)
    assert f[hot].mean() > f.mean()  # heat drives load in Florida


def test_load_models_fit_well():
    r2 = json.loads((RES / "load_models.json").read_text())
    assert all(v["r2"] > 0.7 for v in r2.values())


def test_static_operation_below_rating_never_exceeds_when_dlr_above_slr():
    meta, df = _site("houston")
    df = df.head(24 * 10).reset_index(drop=True)
    case = se.Case(DRAKE, 0.5, 0.5, 75.0, se.CALM_HIGH_MS)
    rows = consequence.evaluate(meta, df, case, 90.0, np.full(len(df), 0.5), peak_multiples=(1.0,))
    st = [r for r in rows if r["rule"] == "static"][0]
    lines = aar.evaluate(meta, df, case, 90.0)
    assert st["exceed_steps"] == int((0.5 * lines.slr > lines.dlr).sum())  # half-loaded line exceeds only if DLR < SLR/2
    assert st["unsafe_steps_unloaded"] == int((lines.dlr < lines.slr).sum())


def test_exceedance_means_conductor_over_limit():
    meta, df = _site("phoenix")
    df = df[(df.wind_ms == 0) & (df.ambient_c > 30)].head(6).reset_index(drop=True)
    case = se.Case(DRAKE, 0.5, 0.5, 75.0, 0.0)
    rows = consequence.evaluate(meta, df, case, 0.0, np.ones(len(df)), peak_multiples=(1.0,))
    st = [r for r in rows if r["rule"] == "static"][0]
    assert st["exceed_steps"] == len(df)            # hot calm hours at full static current
    assert st["max_temp_c"] > 75.0 and st["degree_steps_over"] > 0


def test_consequence_pinned():
    h = json.loads((RES / "consequence_headline.json").read_text())
    for b in ("pessimistic", "optimistic"):
        for k, v in h[f"peak_hours_{b}"].items():
            assert v["aar_uplift_peak"] < v["aar_uplift_all"], k     # AAR headroom shrinks when demand peaks
            assert v["aar_capture_peak"] < 0.3, k
    assert h["pessimistic"]["aar_peak12_max_temp_c"] < 120.0
    assert h["flagged_excluded"] == ["austin_tx"]
    for b in ("pessimistic", "optimistic"):
        lo, hi = h[b]["exceed_hours_ratio_aar_over_static_peak12"]
        assert lo >= 1.0  # serving demand above the static rating can only add exceedances


# ---------- Track 2: transformer ----------

def test_rated_load_at_30c_gives_110c_and_unit_aging():
    r = tx.simulate(tx.DISTRIBUTION_65C, np.ones(400), np.full(400, 30.0), 5.0)
    assert r.hot_spot_c.iloc[-1] == pytest.approx(110.0, abs=1e-6)
    assert r.faa.iloc[-1] == pytest.approx(1.0, abs=1e-6)


def test_aging_factor_doubles_near_117c():
    assert float(tx.aging_factor(110.0)) == pytest.approx(1.0)
    assert float(tx.aging_factor(117.0)) == pytest.approx(np.exp(15000 / 383 - 15000 / 390))
    assert 1.9 < float(tx.aging_factor(117.0)) < 2.1


def test_top_oil_time_constant():
    s = tx.with_(tx.DISTRIBUTION_65C, tau_winding_min=1e-6)
    n = 2000
    r = tx.simulate(s, np.ones(n), np.zeros(n), 1.0, initial="cold")  # step from zero rise to rated load
    i = int(s.tau_oil_min) - 1  # row i holds the state after i + 1 one-minute steps
    assert r.top_oil_c.iloc[i] / s.top_oil_rise_rated_k == pytest.approx(1 - np.exp(-1), abs=1e-9)
    assert r.top_oil_c.iloc[-1] == pytest.approx(s.top_oil_rise_rated_k, rel=1e-4)


def test_hot_week_warmer_than_cold_week():
    for s in ("phoenix", "duluth"):
        assert te.design_day(s, "hot").mean() > te.design_day(s, "cold").mean() + 20


def test_winter_equal_aging_peak_matches():
    spec = tx.DISTRIBUTION_65C
    hot, cold = te.design_day("houston", "hot"), te.design_day("houston", "cold")
    p = te.winter_equal_aging_peak(spec, cold, hot)
    a = te.run_day(spec, cold, p, 2.0)["equivalent_aging"]
    b = te.run_day(spec, hot, 1.2, 2.0)["equivalent_aging"]
    assert a == pytest.approx(b, rel=1e-6) and p > 1.2


def test_transformer_pinned():
    h = json.loads((RES / "transformer_headline.json").read_text())
    assert all(v > 1.0 for v in h["season_ratio_120pct_2h"].values())
    assert all(v > 1.2 for v in h["winter_peak_equal_to_summer_120pct_2h"].values())
    lo, hi = h["iec_cross_check_aging_ratio_range"]
    assert 0.7 < lo and hi < 1.5
    assert h["iec_cross_check_max_peak_hot_spot_diff_c"] < 5.0
    for s in h["season_ratio_120pct_2h"]:
        assert h["cold_aging_multiplier_2h_to_12h_at_120pct"][s] > h["hot_aging_multiplier_2h_to_12h_at_120pct"][s] or s == "san_francisco"


# ---------- Out-of-sample screen ----------

def test_screen_recovers_planted_rule():
    rng = np.random.default_rng(0)
    frames, y = {}, {}
    for i in range(8):
        df = pd.DataFrame({"wind_ms": rng.uniform(0, 6, 2000), "ambient_c": rng.uniform(0, 40, 2000)})
        frames[f"s{i}"] = df
        y[f"s{i}"] = 0.3 * screen.feature(df, 1.0, 30.0)
    feats = screen.feature_table(frames)
    s = screen.fit(feats, pd.Series(y))
    assert (s.w0, s.t0) == (1.0, 30.0) and s.slope == pytest.approx(0.3)


def test_spearman_and_permutation():
    assert screen.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert screen.spearman([1, 2, 3, 4], [40, 30, 20, 10]) == pytest.approx(-1.0)
    assert screen.permutation_p(list(range(10)), list(range(10)), n_perm=2000) < 0.01


def test_screen_pinned():
    d = json.loads((RES / "screen.json").read_text())
    assert d["screen"]["train_n"] == 7
    assert d["holdout_all"]["n"] == 18
    assert d["holdout_all"]["spearman"] > d["baseline_calm_share_all"]["spearman"]
    assert d["holdout_all"]["spearman"] > d["baseline_mean_ambient_spearman_all"]
    assert d["holdout_far"]["permutation_p_one_sided"] < 0.05
    # levels do not transfer across wind sources: stations under-predicted, reanalysis over-predicted
    assert d["holdout_bdg2"]["median_pred_over_truth"] < 1 < d["holdout_nsrdb"]["median_pred_over_truth"]


# ---------- Sensitivity ----------

def _summer_slice(meta_df, n=24 * 10):
    meta, df = meta_df
    july = df[pd.to_datetime(df.time_utc).dt.month == 7].head(n).reset_index(drop=True)
    return meta, july


def test_unsafe_share_falls_as_calm_value_rises():
    from ratinggap import sensitivity
    meta, df = _summer_slice(weather.load_bdg2("tempe_az", 2017))
    assert df.calm.any()
    base = [5.0, 10.0, np.log10(0.03), 0.5, 0.0]
    lo = sensitivity.unsafe_share(meta, df, np.array([0.0, *base]))
    hi = sensitivity.unsafe_share(meta, df, np.array([weather.ASOS_CALM_THRESHOLD_MS, *base]))
    assert lo >= hi


def test_reanalysis_ignores_calm_and_direction_choices():
    from ratinggap import sensitivity
    meta, df = _summer_slice(weather.load_nsrdb("goodwin_creek_ms"))
    assert not df.calm.any()
    a = sensitivity.unsafe_share(meta, df, np.array([0.0, 0.0, 10.0, np.log10(0.03), 0.5, 0.0]))
    b = sensitivity.unsafe_share(meta, df, np.array([1.03, 90.0, 10.0, np.log10(0.03), 0.5, 0.0]))
    assert a == b


def test_sobol_pinned():
    p = RES / "sensitivity_sobol.json"
    if not p.exists():
        pytest.skip("run scripts/run_sensitivity.py")
    d = json.loads(p.read_text())
    st = {k: v["ST"] for k, v in d["sites"].items()}
    assert max(st["tempe_az_2017"], key=st["tempe_az_2017"].get) == "calm_ms"
    g = st["goodwin_creek_ms_2017"]
    assert abs(g["calm_ms"]) < 0.01 and abs(g["unknown_attack_deg"]) < 0.01
