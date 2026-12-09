"""Heat-balance checks: IEEE 738 Annex B values, solar handling, and cross-implementation agreement."""

import numpy as np
import pytest
from pytest import approx

import linerate
from linerate.models.ieee738 import IEEE738

from ratinggap import physics
from ratinggap.assets import DRAKE
from ratinggap.third_party import nrel_dlr_physics as nrel

WHEN = np.datetime64("2016-06-10T14:00")


def annex_b_model():
    span = linerate.Span(conductor=DRAKE.to_linerate(0.5, 0.5),
                         start_tower=linerate.Tower(latitude=43, longitude=0, altitude=0),
                         end_tower=linerate.Tower(latitude=43, longitude=0, altitude=0), num_conductors=1)
    w = linerate.Weather(air_temperature=40, wind_direction=np.radians(90), wind_speed=0.61,
                         ground_albedo=0.5, clearness_ratio=1)
    return IEEE738(span, w, WHEN)


def test_annex_b_solar_heating():
    # IEEE 738 Annex B intermediate value, as pinned by linerate's acceptance tests
    assert annex_b_model().compute_solar_heating() == approx(13.738, abs=0.5)


def test_annex_b_convective_cooling():
    assert annex_b_model().compute_convective_cooling(100.7) == approx(83.061, abs=0.5)


def ew_span(eps=0.8, alpha=0.8, lat=43.0):
    return physics.make_span(DRAKE, eps, alpha, lat, 0.0, 0.0, 90.0)


def test_span_azimuth_matches_request():
    for az in (0.0, 45.0, 90.0, 135.0):
        s = physics.make_span(DRAKE, 0.5, 0.5, 35.0, -100.0, 300.0, az)
        assert np.degrees(s.conductor_azimuth) % 180 == approx(az % 180, abs=0.01)


def test_fixed_solar_intensity_is_alpha_I_D():
    span = ew_span(alpha=0.5)
    w = linerate.Weather(air_temperature=40.0, wind_direction=0.0, wind_speed=0.61, ground_albedo=0.1)
    m = physics.MeasuredSolarIEEE738(span, w, WHEN, fixed_intensity_wm2=1000.0)
    assert float(m.compute_solar_heating()) == approx(0.5 * 1000.0 * DRAKE.diameter_m, rel=1e-12)


def test_measured_solar_zero_at_night_and_clipped():
    span = ew_span()
    w = linerate.Weather(air_temperature=20.0, wind_direction=0.0, wind_speed=1.0, ground_albedo=0.1)
    night = np.array([np.datetime64("2016-06-10T04:00")])  # 04:00 UTC at lon 0 is before sunrise
    m = physics.MeasuredSolarIEEE738(span, w, night, ghi_wm2=np.array([500.0]))
    assert float(m.compute_global_radiation_intensity()[0]) == 0.0
    noon = np.array([np.datetime64("2016-06-10T12:00")])
    clear = physics.MeasuredSolarIEEE738(span, w, noon, ghi_wm2=np.array([1.0e6]))
    base = IEEE738(span, w, noon).compute_global_radiation_intensity()
    assert float(clear.compute_global_radiation_intensity()[0]) == approx(physics.MAX_CLEARNESS * float(np.ravel(base)[0]), rel=1e-9)


def _three_way(ta, ws, attack_deg, tmax, eps, alpha):
    span = ew_span(eps, alpha)
    wdir = np.radians(90 + attack_deg)
    ieee = float(linerate.models.ieee738.IEEE738(
        span, linerate.Weather(air_temperature=ta, wind_direction=wdir, wind_speed=ws, ground_albedo=0.1), WHEN
    ).compute_steady_state_ampacity(tmax, tolerance=0.01))
    cig = float(physics.cigre601_ampacity(span, WHEN, ta, ws, wdir, tmax))
    r_tmax = DRAKE.r_t1_ohm_per_m + (DRAKE.r_t2_ohm_per_m - DRAKE.r_t1_ohm_per_m) * (tmax - 25) / 50
    nr = float(nrel.ampacity(windspeed=ws, pressure=101325, temp_ambient_air=ta + 273.15,
                             wind_conductor_angle=attack_deg, solar_ghi=1000.0,
                             temp_conductor=tmax + 273.15, diameter_conductor=DRAKE.diameter_m,
                             resistance_conductor=r_tmax, emissivity_conductor=eps,
                             absorptivity_conductor=alpha))
    return ieee, cig, nr


def test_three_implementations_agree_within_4pct_at_static_conditions():
    ieee, cig, nr = _three_way(40.0, 0.61, 90.0, 75.0, 0.8, 0.8)
    assert ieee == approx(747, abs=2)
    for other in (cig, nr):
        assert abs(other / ieee - 1) < 0.04


def test_ieee_cigre_gap_opens_in_calm_air():
    ieee, cig, _ = _three_way(40.0, 0.0, 90.0, 75.0, 0.8, 0.8)
    gap = 1 - cig / ieee
    assert 0.08 < gap < 0.15  # 508 A vs 453 A in the scoping run, about 11%


def test_parallel_wind_equals_calm_in_ieee738():
    calm, _, _ = _three_way(40.0, 0.0, 90.0, 75.0, 0.8, 0.8)
    parallel, _, _ = _three_way(40.0, 0.61, 0.0, 75.0, 0.8, 0.8)
    assert parallel == approx(calm, abs=0.05)


def test_static_rating_is_location_independent_except_elevation():
    a = physics.static_ampacity(physics.make_span(DRAKE, 0.5, 0.5, 30.0, -95.0, 0.0, 0.0), 75.0)
    b = physics.static_ampacity(physics.make_span(DRAKE, 0.5, 0.5, 47.0, -112.0, 0.0, 135.0), 75.0)
    hi = physics.static_ampacity(physics.make_span(DRAKE, 0.5, 0.5, 39.8, -104.7, 1650.0, 0.0), 75.0)
    assert a == approx(b, abs=0.05)
    assert hi < a  # thinner air cools less
