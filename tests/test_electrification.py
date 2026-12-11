"""Track 9: EV and heat pump load on a service transformer."""
import numpy as np
import pandas as pd
import pytest

from ratinggap.electrification import (
    EVParams,
    HPParams,
    _repeat_check,
    ev_profiles,
    homes_that_fit,
    hp_profiles,
    stacked_design_day_ev,
    staffell_cop,
)
from ratinggap.transformer import TransformerParams


def _wx(temps_by_day):
    t = np.repeat(np.asarray(temps_by_day, dtype=float), 24)
    n = len(t)
    return pd.DataFrame({"t_air_c": t, "day": np.arange(n) // 24, "hour": np.arange(n) % 24,
                         "month": np.ones(n, dtype=int)})


def test_ev_energy_is_conserved_and_wraps():
    wx = _wx(np.full(20, 5.0))
    rng = np.random.default_rng(0)
    from ratinggap.electrification import ev_sessions

    p = EVParams()
    _, energy = ev_sessions(wx, 4, p, np.random.default_rng(0))
    prof = ev_profiles(wx, 4, p, rng)
    for s in ("unmanaged", "timer", "staggered"):
        assert prof[s].sum() == pytest.approx(energy.sum(), rel=1e-9)
        assert prof[s].max() <= p.charger_kw + 1e-9


def test_timer_and_stagger_never_charge_in_the_evening():
    wx = _wx(np.full(30, 0.0))
    prof = ev_profiles(wx, 6, EVParams(), np.random.default_rng(1))
    evening = (wx["hour"] >= 14).to_numpy()
    assert prof["unmanaged"][evening].sum() > 0
    assert prof["timer"][evening].sum() == 0
    assert prof["staggered"][evening].sum() == 0


def test_cold_raises_ev_energy():
    from ratinggap.electrification import ev_sessions

    p = EVParams(plug_in_prob=1.0, energy_sigma=1e-9)
    _, warm = ev_sessions(_wx(np.full(5, 20.0)), 1, p, np.random.default_rng(2))
    _, cold = ev_sessions(_wx(np.full(5, -10.0)), 1, p, np.random.default_rng(2))
    assert cold.mean() / warm.mean() == pytest.approx(1 + p.cold_per_c * 20.0, rel=1e-6)


def test_staffell_cop_matches_the_regression():
    assert float(staffell_cop(0.0)) == pytest.approx(6.08 - 0.09 * 40 + 0.0005 * 1600)
    assert float(staffell_cop(-15.0)) < float(staffell_cop(5.0))


def test_heat_pump_adds_nothing_above_balance():
    wx = _wx(np.full(10, 25.0))
    assert hp_profiles(wx, 5, HPParams(), np.random.default_rng(3)).sum() == 0.0


def test_heat_pump_with_no_capacity_runs_on_resistance():
    wx = _wx(np.linspace(-10, 10, 10))
    p = HPParams(sizing_ratio=0.0, ua_sigma=0.0, balance_spread_c=0.0)
    elec = hp_profiles(wx, 2, p, np.random.default_rng(4))
    demand = p.ua_kw_per_k * np.maximum(p.balance_c - wx["t_air_c"].to_numpy(), 0.0)
    assert np.allclose(elec, demand[:, None])


def test_stacked_design_day_holds_the_90th_percentile_energy():
    wx = _wx([20.0])
    p = EVParams()
    prof = stacked_design_day_ev(wx, 0, "unmanaged", np.zeros(3, dtype=int), p)
    mu = np.log(p.daily_kwh / p.plug_in_prob) - 0.5 * p.energy_sigma**2
    assert prof.sum(axis=0) == pytest.approx(np.full(3, np.exp(mu + 1.2816 * p.energy_sigma)))
    assert prof.shape == (24, 3)


def test_rated_day_repeated_is_110c_and_unit_aging():
    fe, hs = _repeat_check(np.ones((24, 1)), np.full(24, 30.0), TransformerParams())
    assert hs[0] == pytest.approx(110.0, abs=0.01)
    assert fe[0] == pytest.approx(1.0, rel=1e-3)


def test_homes_that_fit():
    assert homes_that_fit(np.array([True, True, True, False, True])) == 2
    assert homes_that_fit(np.array([True, True, True])) == 2
    assert homes_that_fit(np.array([False, False])) == -1
