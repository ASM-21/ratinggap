"""Track 4: Shapley shares add up exactly, and a factor that does not move gets nothing."""
import numpy as np
import pytest

from ratinggap.attribution import FACTORS, shapley
from ratinggap.heat_balance import DRAKE


def _base():
    return {"ambient": 36.0, "wind_speed": 0.61, "wind_angle": 90.0, "solar": 23.0}


def test_shares_sum_to_total():
    rng = np.random.default_rng(0)
    n = 50
    actual = {"ambient": rng.uniform(-10, 35, n), "wind_speed": rng.uniform(0, 6, n),
              "wind_angle": rng.uniform(0, 90, n), "solar": rng.uniform(0, 25, n)}
    sh = shapley(DRAKE, 75.0, 0.0, _base(), actual)
    np.testing.assert_allclose(sh[list(FACTORS)].sum(axis=1), sh["total"], atol=1e-10)


def test_unchanged_factor_gets_zero():
    actual = dict(_base(), wind_speed=np.array([0.0, 2.0]), ambient=np.array([36.0, 36.0]))
    sh = shapley(DRAKE, 75.0, 0.0, _base(), actual)
    np.testing.assert_allclose(sh["ambient"], 0.0, atol=1e-12)
    np.testing.assert_allclose(sh["solar"], 0.0, atol=1e-12)
    assert sh["wind_speed"].iloc[0] < 0 < sh["wind_speed"].iloc[1]


def test_single_factor_gets_everything():
    actual = dict(_base(), ambient=np.array([10.0]))
    sh = shapley(DRAKE, 75.0, 0.0, _base(), actual)
    assert sh["ambient"].iloc[0] == pytest.approx(sh["total"].iloc[0])
