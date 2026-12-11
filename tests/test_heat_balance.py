"""Track 1: the IEEE 738-2006 heat balance against its own worked example."""
import numpy as np
import pytest

from ratinggap.heat_balance import (DRAKE, ampacity, conductor_temperature, convective_loss,
                                    radiative_loss, solar_gain_ieee, solar_geometry_ieee,
                                    wind_direction_factor)


def test_ieee738_worked_example():
    alt, az = solar_geometry_ieee(30.0, 161, 11.0)
    qs = float(solar_gain_ieee(DRAKE, alt, az, 90.0))
    qc = float(convective_loss(DRAKE, 100.0, 40.0, 0.61, 90.0))
    qr = float(radiative_loss(DRAKE, 100.0, 40.0))
    i = float(ampacity(DRAKE, 100.0, 40.0, 0.61, 90.0, qs))
    assert qs == pytest.approx(22.45, rel=0.01)
    assert qc == pytest.approx(81.93, rel=0.01)
    assert qr == pytest.approx(39.1, rel=0.01)
    assert i == pytest.approx(1025.0, rel=0.01)


def test_temperature_inverts_ampacity():
    t_a = np.array([0.0, 20.0, 40.0])
    wind = np.array([0.0, 0.61, 3.0])
    phi = np.array([90.0, 45.0, 10.0])
    qs = np.array([0.0, 15.0, 22.0])
    i = ampacity(DRAKE, 75.0, t_a, wind, phi, qs)
    tc = conductor_temperature(DRAKE, i, t_a, wind, phi, qs)
    np.testing.assert_allclose(tc, 75.0, atol=0.05)


def test_more_wind_more_ampacity():
    i = ampacity(DRAKE, 75.0, 30.0, np.array([0.0, 0.3, 0.61, 1.5, 5.0]), 90.0, 20.0)
    assert np.all(np.diff(i) > 0)


def test_parallel_wind_cools_less_than_perpendicular():
    assert wind_direction_factor(0.0) < wind_direction_factor(45.0) < wind_direction_factor(90.0)
    assert wind_direction_factor(90.0) == pytest.approx(1.0, abs=1e-9)


def test_hotter_air_lowers_ampacity():
    i = ampacity(DRAKE, 75.0, np.array([0.0, 20.0, 40.0]), 0.61, 90.0, 20.0)
    assert np.all(np.diff(i) < 0)
