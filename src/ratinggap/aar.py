"""Track 4: ambient-adjusted ratings (FERC Order 881) against weather-true ratings.

Order 881 defines an AAR as a rating that reflects an up-to-date forecast of ambient air
temperature, reflects the absence of solar heating at night, applies to no more than an
hour, and is recalculated at least hourly (18 CFR 35.28(b)(12) as amended). Everything
else stays as in the owner's static methodology. Here that means:

    AAR(t) = rating at  ambient(t),  0.61 m/s perpendicular,  1000 W/m2 if the sun is up else 0

with a perfect ambient forecast (the most favourable case for AAR safety). The weather-true
rating (labelled DLR) uses the hour's ambient, wind, direction and measured or modeled solar.

Metrics, pooled over line orientations:
  nominal_capture  mean(AAR - SLR) / mean(DLR - SLR): share of DLR's average gain AAR claims
  safe_capture     mean(min(AAR, DLR) - SLR) / mean(DLR - SLR): the part claimed without exceeding DLR
  aar_unsafe_share P(DLR < AAR), compared with the static rule's P(DLR < SLR)
  night_share_of_aar_unsafe  fraction of AAR-unsafe line-hours with the sun down
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import physics
from .static_error import Case, _hourly_inputs


def evaluate(meta: dict, df: pd.DataFrame, case: Case, azimuth_deg: float, standard: str = "ieee") -> pd.DataFrame:
    span = physics.make_span(case.conductor, case.eps, case.alpha, meta["latitude"], meta["longitude"],
                             meta["elevation_m"], azimuth_deg)
    time = df.time_utc.to_numpy()
    n = len(df)
    slr = physics.static_ampacity(span, case.tmax_c, standard=standard)
    wind, wdir = _hourly_inputs(df, span, case.calm_ms, case.unknown_dir)
    ambient = df.ambient_c.to_numpy(float)
    dlr = physics.ampacity(span, time, ambient, wind, wdir, case.tmax_c, ghi_wm2=df.ghi_wm2.to_numpy(float),
                           standard=standard)
    sun_up = physics.sin_solar_altitude(meta["latitude"], meta["longitude"], time) > physics.SUN_UP_SIN_ALT
    perp = np.full(n, span.conductor_azimuth + np.pi / 2)
    aar = physics.ampacity(span, time, ambient, np.full(n, physics.STATIC_WIND_MS), perp, case.tmax_c,
                           fixed_intensity_wm2=np.where(sun_up, physics.STATIC_SOLAR_WM2, 0.0), standard=standard)
    return pd.DataFrame({"azimuth_deg": azimuth_deg, "slr": slr, "aar": aar, "dlr": dlr, "sun_up": sun_up,
                         "calm": df.calm.to_numpy(bool)})


def summarize(lines: pd.DataFrame) -> dict:
    slr, aar, dlr = lines.slr, lines.aar, lines.dlr
    gain = float((dlr - slr).mean())
    aar_unsafe = dlr < aar
    static_unsafe = dlr < slr
    over = (aar / dlr - 1)[aar_unsafe]
    return {
        "slr_a": float(slr.mean()),
        "mean_aar_uplift": float((aar / slr - 1).mean()),
        "mean_dlr_uplift": float((dlr / slr - 1).mean()),
        "nominal_capture": float((aar - slr).mean()) / gain,
        "safe_capture": float((np.minimum(aar, dlr) - slr).mean()) / gain,
        "static_unsafe_share": float(static_unsafe.mean()),
        "aar_unsafe_share": float(aar_unsafe.mean()),
        "night_share_of_aar_unsafe": float((~lines.sun_up[aar_unsafe]).mean()) if aar_unsafe.any() else float("nan"),
        "night_share_of_hours": float((~lines.sun_up).mean()),
        "calm_share_of_aar_unsafe": float(lines.calm[aar_unsafe].mean()) if aar_unsafe.any() else float("nan"),
        "median_overrating_when_unsafe": float(over.median()) if len(over) else 0.0,
        "share_aar_over_dlr_by_10pct": float((aar > 1.10 * dlr).mean()),
    }
