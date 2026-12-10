"""Global sensitivity of the static-rating unsafe share to the analyst's own choices.

Track 6 (falsification) asks which modelling choice moves the answer most. Instead of
testing choices one at a time, every choice is varied together and the variance of the
unsafe share is decomposed with Sobol indices (Saltelli sampling, SALib).

Choices varied (all ranges are defensible readings, not errors):
  calm_ms             value assigned to a reported calm, 0 to the 1.03 m/s ASOS threshold
  unknown_attack_deg  wind angle to the line for hours with wind but no direction, 0 to 90
  cond_height_m       conductor height the wind is corrected to, 8 to 25 m
  log10_z0            roughness length for the log-law correction, 0.01 to 0.3 m
  eps_alpha           emissivity = absorptivity of the surface (static and hourly alike), 0.3 to 0.9
  standard            IEEE 738 (< 0.5) or CIGRE TB 601 (>= 0.5)
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import physics, weather
from .assets import DRAKE

PROBLEM = {
    "num_vars": 6,
    "names": ["calm_ms", "unknown_attack_deg", "cond_height_m", "log10_z0", "eps_alpha", "standard"],
    "bounds": [[0.0, weather.ASOS_CALM_THRESHOLD_MS], [0.0, 90.0], [8.0, 25.0],
               [np.log10(0.01), np.log10(0.3)], [0.3, 0.9], [0.0, 1.0]],
}
AZIMUTHS_DEG = (0.0, 90.0)
TMAX_C = 75.0


def unsafe_share(meta: dict, df: pd.DataFrame, x: np.ndarray) -> float:
    calm_ms, unk_deg, height, log_z0, eps, std_u = x
    standard = "ieee" if std_u < 0.5 else "cigre"
    z0 = 10.0 ** log_z0
    wind = df.wind_ms.to_numpy(float).copy()
    calm = df.calm.to_numpy(bool)
    wind[calm] = calm_ms
    wind = weather.height_correct(wind, meta["anemometer_height_m"], height, z0)
    time = df.time_utc.to_numpy()
    unsafe = 0
    for az in AZIMUTHS_DEG:
        span = physics.make_span(DRAKE, eps, eps, meta["latitude"], meta["longitude"], meta["elevation_m"], az)
        perp = span.conductor_azimuth + np.pi / 2
        wdir = np.radians(df.wind_dir_deg.to_numpy(float))
        wdir = np.where(calm, perp, wdir)
        if "dir_unknown" in df:
            wdir = np.where(df.dir_unknown.to_numpy(bool), span.conductor_azimuth + np.radians(unk_deg), wdir)
        static = physics.static_ampacity(span, TMAX_C, standard=standard)
        hourly = physics.ampacity(span, time, df.ambient_c.to_numpy(float), wind, wdir, TMAX_C,
                                  ghi_wm2=df.ghi_wm2.to_numpy(float), standard=standard)
        unsafe += int((hourly < static).sum())
    return unsafe / (len(df) * len(AZIMUTHS_DEG))
