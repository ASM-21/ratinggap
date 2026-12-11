"""Track 3: what each rating method says versus what the conductor can actually carry.

Four ways to rate the same span, every hour of a typical year:

* ``static``   one year-round number: design ambient = the station's hottest
               typical-year hour (rounded up), 0.61 m/s wind perpendicular to the
               line, full clear-sky sun with the sun perpendicular to the line.
* ``seasonal`` the same, but May-Oct and Nov-Apr each get their own design ambient.
* ``aar``      ambient-adjusted rating in the sense of FERC Order 881: the hour's
               actual air temperature, the static wind assumption, full clear-sky
               sun by day and none at night.
* ``actual``   the IEEE 738 rating under the hour's measured temperature, wind
               speed, wind direction relative to the line, and measured beam and
               diffuse sunlight. This is the reference ("what the wire can carry").

The design ambient is deliberately chosen to be as conservative as the station's
own typical year allows, so that any hour where a static rating is above the
actual capability cannot be blamed on a too-optimistic temperature assumption.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .heat_balance import (
    DRAKE,
    Conductor,
    ampacity,
    clear_sky_flux,
    solar_gain_measured,
)

SUMMER_MONTHS = (5, 6, 7, 8, 9, 10)
LINE_AZIMUTHS = (0.0, 45.0, 90.0, 135.0)


@dataclass(frozen=True)
class Assumptions:
    """The static assumption set (the numbers a planner writes on the rating sheet)."""

    t_max_c: float = 75.0  # maximum operating temperature
    wind_ms: float = 0.61  # 2 ft/s, the common US planning value
    wind_angle_deg: float = 90.0  # perpendicular, the most favourable angle
    solar_altitude_deg: float = 90.0 - 23.44  # overridden per station: solstice noon
    ambient_round_c: float = 1.0  # design ambient = ceil(max hourly / round) * round
    ambient_offset_c: float = 0.0  # added to design ambient (sensitivity)
    albedo: float = 0.0
    wind_scale: float = 1.0  # multiplies measured wind (height/sheltering sensitivity)
    angle_policy: str = "actual"  # "actual" | "perpendicular" | "min45"
    national_ambient_c: float | None = None  # if set, replaces the local design ambient


@dataclass
class StationRatings:
    station: str
    conductor: str
    assumptions: Assumptions
    design_ambient: dict = field(default_factory=dict)
    frame: pd.DataFrame | None = None  # long frame: hour x line azimuth


def design_ambient(wx: pd.DataFrame, a: Assumptions) -> dict:
    if a.national_ambient_c is not None:
        v = a.national_ambient_c + a.ambient_offset_c
        return {"annual": v, "summer": v, "winter": v}
    summer = wx["month"].isin(SUMMER_MONTHS)
    r = a.ambient_round_c

    def up(x):
        return float(np.ceil(x / r) * r) + a.ambient_offset_c

    return {
        "annual": up(wx["t_air_c"].max()),
        "summer": up(wx.loc[summer, "t_air_c"].max()),
        "winter": up(wx.loc[~summer, "t_air_c"].max()),
    }


def static_solar(cond: Conductor, wx: pd.DataFrame, a: Assumptions) -> float:
    """Clear-sky noon sun at the summer solstice, sun perpendicular to the conductor."""
    lat = wx.attrs["station"].latitude
    alt = 90.0 - abs(lat - 23.44)
    elev = wx.attrs["station"].altitude_m
    return float(cond.absorptivity * clear_sky_flux(alt, elev) * cond.diameter_m)


def relative_wind_angle(wind_dir_deg, line_azimuth_deg):
    """Angle between wind and conductor axis, folded into [0, 90] degrees."""
    d = np.abs((np.asarray(wind_dir_deg, dtype=float) - line_azimuth_deg) % 180.0)
    return np.where(d > 90.0, 180.0 - d, d)


def actual_inputs(cond: Conductor, wx: pd.DataFrame, line_az: float, a: Assumptions):
    """Measured inputs for one line orientation: (t_a, wind, angle, q_s)."""
    wind = wx["wind_ms"].to_numpy() * a.wind_scale
    angle = relative_wind_angle(wx["wind_dir_deg"].to_numpy(), line_az)
    if a.angle_policy == "perpendicular":
        angle = np.full_like(angle, 90.0)
    elif a.angle_policy == "min45":
        angle = np.maximum(angle, 45.0)
    # Calm hours report direction 0; the angle is irrelevant to natural convection,
    # which IEEE 738 uses whenever it exceeds the forced terms.
    qs = solar_gain_measured(cond, wx["dni"].to_numpy(), wx["dhi"].to_numpy(),
                             wx["zenith_deg"].to_numpy(), wx["sun_azimuth_deg"].to_numpy(),
                             line_az, ghi=wx["ghi"].to_numpy(), albedo=a.albedo)
    return wx["t_air_c"].to_numpy(), wind, angle, qs


def rate_station(wx: pd.DataFrame, cond: Conductor = DRAKE, a: Assumptions = Assumptions(),
                 line_azimuths=LINE_AZIMUTHS) -> StationRatings:
    st = wx.attrs["station"]
    elev = st.altitude_m
    amb = design_ambient(wx, a)
    qs_static = static_solar(cond, wx, a)
    summer = wx["month"].isin(SUMMER_MONTHS).to_numpy()
    n = len(wx)

    static = float(ampacity(cond, a.t_max_c, amb["annual"], a.wind_ms, a.wind_angle_deg,
                            qs_static, elev))
    seas_s = float(ampacity(cond, a.t_max_c, amb["summer"], a.wind_ms, a.wind_angle_deg,
                            qs_static, elev))
    seas_w = float(ampacity(cond, a.t_max_c, amb["winter"], a.wind_ms, a.wind_angle_deg,
                            qs_static, elev))
    day = (wx["zenith_deg"].to_numpy() < 90.0)
    aar = ampacity(cond, a.t_max_c, wx["t_air_c"].to_numpy(), a.wind_ms, a.wind_angle_deg,
                   np.where(day, qs_static, 0.0), elev)

    frames = []
    for az in line_azimuths:
        t_a, wind, angle, qs = actual_inputs(cond, wx, az, a)
        act = ampacity(cond, a.t_max_c, t_a, wind, angle, qs, elev)
        frames.append(pd.DataFrame({
            "station": st.key,
            "line_azimuth": az,
            "hour_index": np.arange(n),
            "day": wx["day"].to_numpy(),
            "month": wx["month"].to_numpy(),
            "hour": wx["hour"].to_numpy(),
            "t_air_c": t_a,
            "wind_ms": wind,
            "wind_angle": angle,
            "q_s": qs,
            "wind_measured": wx["wind_measured"].to_numpy(),
            "source_year": wx["source_year"].to_numpy(),
            "static": static,
            "seasonal": np.where(summer, seas_s, seas_w),
            "aar": aar,
            "actual": act,
        }))
    out = StationRatings(st.key, cond.name, a, amb, pd.concat(frames, ignore_index=True))
    out.design_ambient["static_qs_w_m"] = qs_static
    return out


METHODS = ("static", "seasonal", "aar")


def gap_summary(fr: pd.DataFrame, method: str) -> dict:
    """Direction and size of the error of one rating method against the actual rating."""
    rating = fr[method].to_numpy()
    act = fr["actual"].to_numpy()
    over = rating > act  # non-conservative: the sheet says more than the wire can carry
    short = (rating - act) / rating
    ratio = act / rating
    return {
        "hours": int(len(fr)),
        "frac_nonconservative": float(over.mean()),
        "median_shortfall_when_over": float(np.median(short[over])) if over.any() else 0.0,
        "p95_shortfall_when_over": float(np.quantile(short[over], 0.95)) if over.any() else 0.0,
        "worst_shortfall": float(short.max()),
        "median_headroom_ratio": float(np.median(ratio)),
        "p05_headroom_ratio": float(np.quantile(ratio, 0.05)),
        "mean_headroom_ratio": float(ratio.mean()),
    }


def block_bootstrap_frac(fr: pd.DataFrame, method: str, reps: int = 1000, seed: int = 7):
    """95% CI for the non-conservative fraction, resampling whole days.

    Hours within a day share weather, so treating 8760 x 4 rows as independent
    would understate uncertainty (pseudo-replication). Days are the resampling unit,
    and all four line orientations of a day move together.
    """
    rng = np.random.default_rng(seed)
    over = (fr[method] > fr["actual"]).to_numpy()
    days = fr["day"].to_numpy()
    n_days = int(days.max()) + 1
    per_day = np.bincount(days, weights=over, minlength=n_days)
    cnt = np.bincount(days, minlength=n_days)
    draws = rng.integers(0, n_days, size=(reps, n_days))
    fracs = per_day[draws].sum(axis=1) / cnt[draws].sum(axis=1)
    return float(np.quantile(fracs, 0.025)), float(np.quantile(fracs, 0.975))


AAR_WIND_SWEEP = (0.0, 0.2, 0.3, 0.4, 0.5, 0.61)


def aar_wind_sweep(sr: StationRatings, wx: pd.DataFrame, cond: Conductor = DRAKE,
                   winds=AAR_WIND_SWEEP) -> dict:
    """What wind assumption would make an ambient-adjusted rating as safe as the static one?

    For each assumed wind speed, the AAR is recomputed (actual ambient, day/night
    clear-sky sun) and compared with the actual capability. Reported per wind:
    the non-conservative fraction and the median gain over the static rating.
    """
    fr = sr.frame
    a = sr.assumptions
    qs = sr.design_ambient["static_qs_w_m"]
    reps = len(fr) // len(wx)
    day = np.tile(wx["zenith_deg"].to_numpy() < 90.0, reps)
    elev = wx.attrs["station"].altitude_m
    out = {}
    for w in winds:
        aar = ampacity(cond, a.t_max_c, fr["t_air_c"].to_numpy(), w, a.wind_angle_deg,
                       np.where(day, qs, 0.0), elev)
        out[f"{w:.2f}"] = {
            "frac_nonconservative": float((aar > fr["actual"].to_numpy()).mean()),
            "median_gain_over_static": float(np.median(aar / fr["static"].to_numpy())),
        }
    return out
