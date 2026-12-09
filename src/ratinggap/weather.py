"""Hourly weather schema and adapters.

Every adapter returns the same frame so tracks never see source-specific columns:

    time_utc       numpy datetime64[s], middle of the hour, UTC
    ambient_c      dry-bulb air temperature [deg C]
    wind_ms        wind speed at the anemometer [m/s]
    wind_dir_deg   direction the wind blows FROM, degrees east of north
    ghi_wm2        global horizontal irradiance [W/m2]
    calm           True where the source reported exactly zero wind

and a metadata dict with site, latitude, longitude, elevation_m, tz_hours,
anemometer_height_m, calm_threshold_ms and weather_type.

Why the calm flag exists: ASOS airport anemometers have a 2-knot starting
threshold and report anything at or below 2 knots (1.03 m/s) as calm
(https://www.weather.gov/asos/WindSensor.html). An EPW zero therefore means
"somewhere between 0 and 1.03 m/s", which straddles the 0.61 m/s static
rating assumption. Tracks must bracket calm hours, never treat them as known.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "weather"
ASOS_CALM_THRESHOLD_MS = 2 * 0.514444  # 2 knots

# EPW column positions (EnergyPlus Auxiliary Programs, Weather Converter, EPW data dictionary)
_EPW_DRY_BULB = 6
_EPW_GHI = 13
_EPW_WIND_DIR = 20
_EPW_WIND_SPEED = 21


@dataclass(frozen=True)
class Site:
    site_id: str
    climate: str
    file: str
    source_repo: str
    commit: str
    source_path: str
    sha256_uncompressed: str
    weather_type: str


def load_manifest(data_dir: Path = DATA_DIR) -> list[Site]:
    with open(data_dir / "MANIFEST.csv", newline="") as f:
        return [
            Site(**{k: r[k] for k in Site.__dataclass_fields__})
            for r in csv.DictReader(f)
        ]


def _read_bytes(path: Path) -> bytes:
    if path.suffix == ".gz":
        with gzip.open(path, "rb") as g:
            return g.read()
    return path.read_bytes()


def read_epw(path: Path, expected_sha256: str | None = None) -> tuple[dict, pd.DataFrame]:
    """Parse a typical-year EPW into the shared hourly schema.

    Typical-year files splice months from different years, so timestamps are placed
    on a nominal non-leap year (2017). Only solar geometry uses the date.
    """
    raw = _read_bytes(Path(path))
    if expected_sha256 is not None:
        got = hashlib.sha256(raw).hexdigest()
        if got != expected_sha256:
            raise ValueError(f"{path}: sha256 {got} does not match manifest {expected_sha256}")
    lines = raw.decode("latin-1").splitlines()
    loc = lines[0].split(",")
    meta = {
        "city": loc[1],
        "state": loc[2],
        "wmo": loc[5],
        "latitude": float(loc[6]),
        "longitude": float(loc[7]),
        "tz_hours": float(loc[8]),
        "elevation_m": float(loc[9]),
        "anemometer_height_m": 10.0,
        "calm_threshold_ms": ASOS_CALM_THRESHOLD_MS,
    }
    rows = [ln.split(",") for ln in lines[8:] if ln.strip()]
    if len(rows) != 8760:
        raise ValueError(f"{path}: expected 8760 hourly rows, got {len(rows)}")
    month = np.array([int(r[1]) for r in rows])
    day = np.array([int(r[2]) for r in rows])
    hour = np.array([int(r[3]) for r in rows])  # 1..24, hour ending, local standard time

    nominal = pd.Timestamp("2017-01-01")
    local_mid = pd.to_datetime(
        {"year": 2017, "month": month, "day": day}
    ) + pd.to_timedelta(hour - 0.5, unit="h")
    expected = nominal + pd.to_timedelta(np.arange(8760) + 0.5, unit="h")
    if not (local_mid.values == expected.values).all():
        raise ValueError(f"{path}: rows are not a contiguous Jan 1 to Dec 31 hourly sequence")
    time_utc = (local_mid - pd.to_timedelta(meta["tz_hours"], unit="h")).values.astype("datetime64[s]")

    df = pd.DataFrame(
        {
            "time_utc": time_utc,
            "ambient_c": [float(r[_EPW_DRY_BULB]) for r in rows],
            "wind_ms": [float(r[_EPW_WIND_SPEED]) for r in rows],
            "wind_dir_deg": [float(r[_EPW_WIND_DIR]) for r in rows],
            "ghi_wm2": [float(r[_EPW_GHI]) for r in rows],
        }
    )
    # EPW missing-value codes (wind speed 999, direction 999, GHI 9999, dry bulb 99.9)
    bad = (df.wind_ms >= 999) | (df.wind_dir_deg > 360) | (df.ghi_wm2 >= 9999) | (df.ambient_c >= 99.9)
    if bad.any():
        raise ValueError(f"{path}: {int(bad.sum())} rows carry EPW missing-value codes")
    df["calm"] = df.wind_ms == 0.0
    return meta, df


def load_site(site: Site, data_dir: Path = DATA_DIR) -> tuple[dict, pd.DataFrame]:
    meta, df = read_epw(data_dir / site.file, expected_sha256=site.sha256_uncompressed)
    meta.update(site_id=site.site_id, climate=site.climate, weather_type=site.weather_type)
    return meta, df
