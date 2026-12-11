"""Tracks 5 and 6: conductor thermal inertia and the bilinear ACSR sag model."""
import numpy as np
import pytest

from ratinggap.heat_balance import DRAKE, conductor_temperature
from ratinggap.sag import ACSRSpan
from ratinggap.transient import simulate_year, time_constant


def test_transient_settles_on_steady_state():
    hours = 6
    cur = np.full(hours, 900.0)
    tmax, mark = simulate_year(DRAKE, cur, np.full(hours, 25.0), np.full(hours, 0.61),
                               np.full(hours, 90.0), np.full(hours, 10.0), dt_s=30.0)
    ss = float(conductor_temperature(DRAKE, 900.0, 25.0, 0.61, 90.0, 10.0))
    assert mark[-1, 0] == pytest.approx(ss, abs=0.1)


def test_time_constant_minutes_not_hours():
    t0 = float(conductor_temperature(DRAKE, 400.0, 25.0, 0.61, 90.0, 10.0))
    tau, _ = time_constant(DRAKE, 400.0, 900.0, 25.0, 0.61, 90.0, 10.0, t0)
    assert 5 * 60 < tau < 30 * 60
    tau_calm, _ = time_constant(DRAKE, 400.0, 700.0, 25.0, 0.0, 90.0, 10.0,
                                float(conductor_temperature(DRAKE, 400.0, 25.0, 0.0, 90.0, 10.0)))
    assert tau_calm > tau


def test_sag_grows_with_temperature():
    span = ACSRSpan()
    sags = np.array([span.sag(t) for t in (0.0, 25.0, 50.0, 75.0, 100.0, 150.0)])
    assert np.all(np.diff(sags) > 0)


def test_tension_at_reference_is_everyday_setting():
    span = ACSRSpan()
    assert span.tension(span.t_ref_c) == pytest.approx(span.everyday_tension_frac * span.rbs_n, rel=1e-3)


def test_knee_point_falls_with_aluminium_creep():
    knees = [ACSRSpan(al_creep_strain=c).knee_point_c() for c in (0.0, 3e-4, 6e-4)]
    assert knees[0] > knees[1] > knees[2]
