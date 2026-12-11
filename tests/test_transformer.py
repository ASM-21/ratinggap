"""Track 7: IEEE C57.91 Clause 7 thermal model."""
import numpy as np
import pytest

from ratinggap.transformer import (TransformerParams, aging_factor, equal_aging_peak,
                                   peak_for_hotspot_limit, simulate, steady_hot_spot)


def test_rated_point_is_110c_and_unit_aging():
    assert float(steady_hot_spot(1.0, 30.0)) == pytest.approx(110.0)
    assert float(aging_factor(110.0)) == pytest.approx(1.0)


def test_aging_doubles_roughly_every_six_to_seven_degrees():
    ratio = float(aging_factor(117.0) / aging_factor(110.0))
    assert 1.8 < ratio < 2.3


def test_simulation_reaches_steady_hot_spot():
    hours = 48
    mean, mx, faa = simulate(np.full(hours, 1.0), np.full(hours, 30.0))
    assert mx[-1, 0] == pytest.approx(110.0, abs=0.01)
    assert faa[-1, 0] == pytest.approx(1.0, rel=1e-3)


def test_flat_load_equal_aging_peak_is_one_at_rated_ambient():
    hours = 24 * 30
    prof = np.ones(hours)
    amb = np.full(hours, 30.0)
    assert equal_aging_peak(prof, amb) == pytest.approx(1.0, rel=0.01)
    assert peak_for_hotspot_limit(prof, amb, 110.0) == pytest.approx(1.0, rel=0.01)


def test_longer_oil_time_constant_damps_daily_peak():
    hours = 24 * 5
    prof = np.where((np.arange(hours) % 24 >= 17) & (np.arange(hours) % 24 < 21), 1.2, 0.5)
    amb = np.full(hours, 30.0)
    _, fast, _ = simulate(prof, amb, TransformerParams(tau_to_h=1.0))
    _, slow, _ = simulate(prof, amb, TransformerParams(tau_to_h=5.0))
    assert slow[-24:].max() < fast[-24:].max()
