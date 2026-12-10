"""Conductor heat balance via linerate, with measured or fixed solar input.

linerate's IEEE 738 model computes clear-sky solar heating from sun geometry. Hourly
weather files give measured GHI instead, so `RatingModel` scales IEEE's own
geometry-aware clear-sky intensity by a clearness index k = GHI / GHI_clear, where
GHI_clear is IEEE's clear-sky flux on a horizontal surface. Static ratings use a
fixed effective intensity on the conductor (1000 W/m2, the NREL 2024 static basis).
"""

from __future__ import annotations

import numpy as np
import linerate
from linerate.equations import ieee738, solar_angles
from linerate.models.cigre601 import Cigre601
from linerate.models.ieee738 import IEEE738

from .assets import ConductorSpec

# Static basis used throughout: NREL 2024 SLR, also the common US book-rating set.
STATIC_AMBIENT_C = 40.0
STATIC_WIND_MS = 0.61
STATIC_ATTACK_DEG = 90.0
STATIC_SOLAR_WM2 = 1000.0
MAX_CLEARNESS = 1.2  # cloud-edge enhancement can push GHI above clear sky briefly
SUN_UP_SIN_ALT = 0.0


def sin_solar_altitude(lat_deg, lon_deg, time):
    omega = solar_angles.compute_hour_angle_relative_to_noon(time, lon_deg)
    delta = solar_angles.compute_solar_declination(time)
    return np.asarray(solar_angles.compute_sin_solar_altitude(lat_deg, delta, omega), dtype=float)


def ieee_clear_sky_ghi(lat_deg, lon_deg, elev_m, time):
    """IEEE 738 clear-atmosphere flux on a horizontal surface, elevation-corrected [W/m2]."""
    sin_h = sin_solar_altitude(lat_deg, lon_deg, time)
    with np.errstate(invalid="ignore"):
        q_s = ieee738.solar_heating.compute_total_heat_flux_density(np.clip(sin_h, 1e-6, 1), True)
        k_solar = ieee738.solar_heating.compute_solar_altitude_correction_factor(elev_m)
        q_se = ieee738.solar_heating.compute_elevation_correction_factor(k_solar, q_s)
    return np.where(sin_h > SUN_UP_SIN_ALT, q_se * np.clip(sin_h, 0, 1), 0.0)


def kasten_czeplak_ghi(clear_ghi, oktas):
    """Cloud-cover GHI model, Kasten and Czeplak (1980): G = G_clear (1 - 0.75 (N/8)^3.4).

    ISD code 9 (sky obscured) is treated as 8 oktas.
    """
    n = np.clip(np.asarray(oktas, dtype=float), 0, 8)
    return np.asarray(clear_ghi, dtype=float) * (1 - 0.75 * (n / 8.0) ** 3.4)


class _MeasuredSolar:
    """Solar input from measured GHI or a fixed intensity, identical across standards.

    The clear-sky intensity on the conductor always comes from IEEE 738's sun-angle model,
    so that switching to CIGRE 601 changes convection and radiation only, not solar input.
    """

    def __init__(self, span, weather, time, ghi_wm2=None, fixed_intensity_wm2=None):
        super().__init__(span, weather, time)
        if (ghi_wm2 is None) == (fixed_intensity_wm2 is None):
            raise ValueError("give exactly one of ghi_wm2 or fixed_intensity_wm2")
        self._ghi = None if ghi_wm2 is None else np.asarray(ghi_wm2, dtype=float)
        self._fixed = fixed_intensity_wm2
        self._ieee_geometry = IEEE738(span, weather, time) if self._ghi is not None else None

    def sin_solar_altitude(self):
        return sin_solar_altitude(self.span.latitude, self.span.longitude, self.time)

    def compute_global_radiation_intensity(self):
        if self._fixed is not None:
            return np.asarray(self._fixed, dtype=float)
        clear_on_conductor = np.asarray(self._ieee_geometry.compute_global_radiation_intensity(), dtype=float)
        sun_up = self.sin_solar_altitude() > SUN_UP_SIN_ALT
        ghi_clear = ieee_clear_sky_ghi(self.span.latitude, self.span.longitude,
                                       self.span.conductor_altitude, self.time)
        with np.errstate(invalid="ignore", divide="ignore"):
            k = np.where(ghi_clear > 1.0, self._ghi / ghi_clear, 0.0)
        k = np.clip(k, 0.0, MAX_CLEARNESS)
        return np.where(sun_up, np.clip(clear_on_conductor, 0, None) * k, 0.0)


class MeasuredSolarIEEE738(_MeasuredSolar, IEEE738):
    """IEEE 738 with solar heating from measured GHI or a fixed intensity."""


class MeasuredSolarCigre601(_MeasuredSolar, Cigre601):
    """CIGRE TB 601 convection and radiation with the same solar input as MeasuredSolarIEEE738."""


MODELS = {"ieee": MeasuredSolarIEEE738, "cigre": MeasuredSolarCigre601}


def make_span(spec: ConductorSpec, eps: float, alpha: float, lat: float, lon: float,
              elev_m: float, azimuth_deg: float) -> linerate.Span:
    """A short span pointing along `azimuth_deg` (east of north)."""
    d = 0.001
    dlat = d * np.cos(np.radians(azimuth_deg))
    dlon = d * np.sin(np.radians(azimuth_deg)) / np.cos(np.radians(lat))
    a = linerate.Tower(latitude=lat, longitude=lon, altitude=elev_m)
    b = linerate.Tower(latitude=lat + dlat, longitude=lon + dlon, altitude=elev_m)
    return linerate.Span(conductor=spec.to_linerate(eps, alpha), start_tower=a, end_tower=b, num_conductors=1)


def thermal_model(span, time, ambient_c, wind_ms, wind_dir_rad, ghi_wm2=None,
                  fixed_intensity_wm2=None, standard="ieee"):
    w = linerate.Weather(air_temperature=ambient_c, wind_direction=wind_dir_rad,
                         wind_speed=wind_ms, ground_albedo=0.1)
    return MODELS[standard](span, w, time, ghi_wm2=ghi_wm2, fixed_intensity_wm2=fixed_intensity_wm2)


def ampacity(span, time, ambient_c, wind_ms, wind_dir_rad, tmax_c, ghi_wm2=None,
             fixed_intensity_wm2=None, tolerance_a=0.01, standard="ieee"):
    m = thermal_model(span, time, ambient_c, wind_ms, wind_dir_rad, ghi_wm2, fixed_intensity_wm2, standard)
    return np.asarray(m.compute_steady_state_ampacity(tmax_c, tolerance=tolerance_a), dtype=float)


def conductor_temperature(span, time, ambient_c, wind_ms, wind_dir_rad, current_a, ghi_wm2=None,
                          fixed_intensity_wm2=None, standard="ieee"):
    """Steady-state conductor temperature carrying `current_a` [deg C]."""
    m = thermal_model(span, time, ambient_c, wind_ms, wind_dir_rad, ghi_wm2, fixed_intensity_wm2, standard)
    # bracket from ambient upward: below ambient the IEEE natural-convection term is undefined
    return np.asarray(m.compute_conductor_temperature(current_a, min_temperature=ambient_c, max_temperature=500.0,
                                                      tolerance=0.05), dtype=float)


def static_ampacity(span, tmax_c, tolerance_a=0.01, standard="ieee"):
    """Book rating: 40 C, 0.61 m/s perpendicular, 1000 W/m2 on the conductor."""
    perpendicular = np.radians(np.degrees(span.conductor_azimuth) + STATIC_ATTACK_DEG)
    return float(ampacity(span, np.datetime64("2017-07-01T12:00"), STATIC_AMBIENT_C, STATIC_WIND_MS,
                          perpendicular, tmax_c, fixed_intensity_wm2=STATIC_SOLAR_WM2,
                          tolerance_a=tolerance_a, standard=standard))


def cigre601_ampacity(span, time, ambient_c, wind_ms, wind_dir_rad, tmax_c, tolerance_a=0.01):
    """CIGRE TB 601 with its own clear-sky solar, for cross-checks only."""
    w = linerate.Weather(air_temperature=ambient_c, wind_direction=wind_dir_rad,
                         wind_speed=wind_ms, ground_albedo=0.1)
    return np.asarray(Cigre601(span, w, time).compute_steady_state_ampacity(tmax_c, tolerance=tolerance_a), dtype=float)
