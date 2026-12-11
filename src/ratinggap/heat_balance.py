"""Track 1: IEEE 738 steady-state conductor heat balance.

Implements the steady-state heat balance of IEEE Std 738-2006 in SI units:

    q_c + q_r = q_s + I^2 R(T_c)

Every function is vectorized over numpy arrays so a full year of hourly weather
can be evaluated in one call. Validation against the standard's own worked
example (795 kcmil 26/7 ACSR "Drake") is pinned in tests/test_heat_balance.py.

Notation follows the standard: D in metres here (the standard's SI equations
quote D in mm; the constants below are converted, e.g. 0.0372 * 1000**0.52 = 1.35).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

# IEEE 738 clear-atmosphere total heat flux polynomial, Q_s(H_c) in W/m^2,
# solar altitude H_c in degrees.
_CLEAR_SKY = (-42.2391, 63.8044, -1.9220, 3.46921e-2, -3.61118e-4, 1.94318e-6, -4.07608e-9)


@dataclass(frozen=True)
class Conductor:
    """Bare overhead conductor. Resistances are AC resistance per metre."""

    name: str
    diameter_m: float
    r_low: float  # ohm/m at t_low
    r_high: float  # ohm/m at t_high
    t_low: float = 25.0
    t_high: float = 75.0
    emissivity: float = 0.8
    absorptivity: float = 0.8
    heat_capacity: float = 1310.0  # J/(m K), sum of m*Cp over strand materials
    # Mechanical properties for the sag track (composite, linear-elastic simplification)
    mass_kg_m: float = 1.628
    area_m2: float = 468.6e-6
    modulus_pa: float = 69.0e9
    expansion_per_c: float = 18.9e-6
    rated_breaking_n: float = 140.1e3

    def resistance(self, t_c):
        """Linear interpolation (and extrapolation) of AC resistance, IEEE 738 eq. 10."""
        t_c = np.asarray(t_c, dtype=float)
        slope = (self.r_high - self.r_low) / (self.t_high - self.t_low)
        return self.r_low + slope * (t_c - self.t_low)


# 795 kcmil 26/7 ACSR "Drake": values used in the IEEE 738-2006 worked example.
DRAKE = Conductor("Drake 795 ACSR 26/7", 28.14e-3, 7.283e-5, 8.688e-5)

# Approximate catalog values, used only for the conductor-size sensitivity in
# Track 8. They are not used for any headline number.
LINNET = Conductor(
    "Linnet 336.4 ACSR 26/7 (approx.)", 18.29e-3, 1.724e-4, 2.052e-4,
    heat_capacity=560.0, mass_kg_m=0.688, area_m2=198.0e-6, rated_breaking_n=63.4e3,
)
FALCON = Conductor(
    "Falcon 1590 ACSR 54/19 (approx.)", 39.24e-3, 3.83e-5, 4.50e-5,
    heat_capacity=2610.0, mass_kg_m=3.040, area_m2=908.0e-6, rated_breaking_n=244.0e3,
)

CONDUCTORS = {"drake": DRAKE, "linnet": LINNET, "falcon": FALCON}


def air_properties(t_film, elevation_m=0.0):
    """Dynamic viscosity (Pa s), density (kg/m^3), thermal conductivity (W/m K).

    IEEE 738-2006 eqs. 13a, 14a, 15a.
    """
    t_film = np.asarray(t_film, dtype=float)
    mu = 1.458e-6 * (t_film + 273.0) ** 1.5 / (t_film + 383.4)
    rho = (1.293 - 1.525e-4 * elevation_m + 6.379e-9 * elevation_m**2) / (1.0 + 0.00367 * t_film)
    k = 2.424e-2 + 7.477e-5 * t_film - 4.407e-9 * t_film**2
    return mu, rho, k


def wind_direction_factor(phi_deg):
    """K_angle for angle phi between wind and conductor axis (IEEE 738 eq. 4a)."""
    phi = np.radians(np.asarray(phi_deg, dtype=float))
    return 1.194 - np.cos(phi) + 0.194 * np.cos(2 * phi) + 0.368 * np.sin(2 * phi)


def convective_loss(cond: Conductor, t_c, t_a, wind_ms, phi_deg=90.0, elevation_m=0.0,
                    return_parts=False):
    """Convective cooling q_c in W/m: the larger of forced (q_c1, q_c2) and natural (q_cn)."""
    t_c = np.asarray(t_c, dtype=float)
    t_a = np.asarray(t_a, dtype=float)
    wind = np.maximum(np.asarray(wind_ms, dtype=float), 0.0)
    dt = np.maximum(t_c - t_a, 0.0)
    mu, rho, k = air_properties((t_c + t_a) / 2.0, elevation_m)
    re = cond.diameter_m * rho * wind / mu
    k_angle = wind_direction_factor(phi_deg)
    qc1 = k_angle * (1.01 + 1.35 * re**0.52) * k * dt
    qc2 = k_angle * 0.754 * re**0.6 * k * dt
    qcn = 3.645 * np.sqrt(rho) * cond.diameter_m**0.75 * dt**1.25
    qc = np.maximum(np.maximum(qc1, qc2), qcn)
    if return_parts:
        return qc, qc1, qc2, qcn
    return qc


def radiative_loss(cond: Conductor, t_c, t_a):
    """Radiated heat loss q_r in W/m (IEEE 738 eq. 7b, D in metres)."""
    t_c = np.asarray(t_c, dtype=float)
    t_a = np.asarray(t_a, dtype=float)
    return 17.8 * cond.diameter_m * cond.emissivity * (
        ((t_c + 273.0) / 100.0) ** 4 - ((t_a + 273.0) / 100.0) ** 4
    )


def clear_sky_flux(altitude_deg, elevation_m=0.0):
    """IEEE 738 clear-atmosphere solar heat flux (W/m^2) with elevation correction."""
    h = np.clip(np.asarray(altitude_deg, dtype=float), 0.0, 90.0)
    q = sum(c * h**i for i, c in enumerate(_CLEAR_SKY))
    k_solar = 1.0 + 1.148e-4 * elevation_m - 1.108e-8 * elevation_m**2
    return np.where(h > 0, np.maximum(q, 0.0) * k_solar, 0.0)


def solar_geometry_ieee(lat_deg, day_of_year, solar_hour):
    """IEEE 738 Annex solar altitude and azimuth (degrees) from local solar time."""
    lat = np.radians(lat_deg)
    decl = np.radians(23.4583 * np.sin(np.radians((284.0 + day_of_year) / 365.0 * 360.0)))
    omega = np.radians((np.asarray(solar_hour, dtype=float) - 12.0) * 15.0)
    sin_h = np.cos(lat) * np.cos(decl) * np.cos(omega) + np.sin(lat) * np.sin(decl)
    alt = np.degrees(np.arcsin(np.clip(sin_h, -1, 1)))
    chi = np.sin(omega) / (np.sin(lat) * np.cos(omega) - np.cos(lat) * np.tan(decl))
    omega_deg = np.degrees(omega)
    # Azimuth constant C from the standard's table
    c = np.where(
        omega_deg < 0,
        np.where(chi >= 0, 0.0, 180.0),
        np.where(chi >= 0, 180.0, 360.0),
    )
    az = c + np.degrees(np.arctan(chi))
    return alt, az


def solar_gain_ieee(cond: Conductor, altitude_deg, sun_azimuth_deg, line_azimuth_deg,
                    elevation_m=0.0):
    """Solar heat gain q_s (W/m) under the standard's clear-sky assumption."""
    alt = np.radians(np.asarray(altitude_deg, dtype=float))
    theta = np.arccos(np.cos(alt) * np.cos(np.radians(sun_azimuth_deg - line_azimuth_deg)))
    return cond.absorptivity * clear_sky_flux(np.degrees(alt), elevation_m) * np.sin(theta) * cond.diameter_m


def solar_gain_measured(cond: Conductor, dni, dhi, zenith_deg, sun_azimuth_deg,
                        line_azimuth_deg, ghi=None, albedo=0.0):
    """Solar heat gain (W/m) from measured beam and diffuse irradiance.

    Beam: DNI times the sine of the angle between sun and conductor axis.
    Diffuse: an isotropic sky hemisphere intercepted by a horizontal cylinder
    delivers DHI * pi/2 per unit diameter (integral of sin(psi) over the upper
    hemisphere is pi^2/2, and DHI = pi * L). Ground reflection adds
    albedo * GHI * pi/2 from the lower hemisphere when albedo > 0.
    """
    zen = np.radians(np.asarray(zenith_deg, dtype=float))
    alt = np.pi / 2 - zen
    cos_theta = np.cos(alt) * np.cos(np.radians(np.asarray(sun_azimuth_deg) - line_azimuth_deg))
    sin_theta = np.sqrt(np.clip(1.0 - cos_theta**2, 0.0, 1.0))
    beam = np.where(alt > 0, np.asarray(dni, dtype=float) * sin_theta, 0.0)
    diffuse = np.asarray(dhi, dtype=float) * np.pi / 2.0
    reflected = 0.0 if ghi is None else albedo * np.asarray(ghi, dtype=float) * np.pi / 2.0
    return cond.absorptivity * cond.diameter_m * (beam + diffuse + reflected)


def ampacity(cond: Conductor, t_max, t_a, wind_ms, phi_deg, q_s, elevation_m=0.0):
    """Steady-state thermal rating (A) that holds the conductor at t_max."""
    qc = convective_loss(cond, t_max, t_a, wind_ms, phi_deg, elevation_m)
    qr = radiative_loss(cond, t_max, t_a)
    net = np.maximum(qc + qr - np.asarray(q_s, dtype=float), 0.0)
    return np.sqrt(net / cond.resistance(t_max))


def conductor_temperature(cond: Conductor, current_a, t_a, wind_ms, phi_deg, q_s,
                          elevation_m=0.0, t_hi=500.0, iters=60):
    """Steady-state conductor temperature (deg C) for a given current, by bisection.

    The heat balance residual q_c + q_r - q_s - I^2 R(T) is monotone increasing in T
    over the physical range, so bisection on [T_a, t_hi] converges for every element.
    """
    i2 = np.asarray(current_a, dtype=float) ** 2
    t_a = np.asarray(t_a, dtype=float)
    shape = np.broadcast(i2, t_a, np.asarray(wind_ms), np.asarray(phi_deg), np.asarray(q_s)).shape
    lo = np.broadcast_to(t_a, shape).astype(float).copy()
    hi = np.full(shape, t_hi)
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        resid = (convective_loss(cond, mid, t_a, wind_ms, phi_deg, elevation_m)
                 + radiative_loss(cond, mid, t_a) - q_s - i2 * cond.resistance(mid))
        heating = resid < 0
        lo = np.where(heating, mid, lo)
        hi = np.where(heating, hi, mid)
    return 0.5 * (lo + hi)
