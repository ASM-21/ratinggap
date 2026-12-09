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
    set: str  # "headline" sites carry the session 1 results; "comparison" sites pair with actual-year data


def load_manifest(data_dir: Path = DATA_DIR, which: str | None = "headline") -> list[Site]:
    with open(data_dir / "MANIFEST.csv", newline="") as f:
        sites = [Site(**{k: r[k] for k in Site.__dataclass_fields__}) for r in csv.DictReader(f)]
    return [s for s in sites if which is None or s.set == which]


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


# ---------------------------------------------------------------------------
# Actual-year sources (session 2)
# ---------------------------------------------------------------------------

ROOT_DATA = Path(__file__).resolve().parents[2] / "data"
NSRDB_FILE = ROOT_DATA / "nsrdb" / "nsrdb_2017_8sites.csv.gz"
NSRDB_SHA256 = "e446ef97d01b365985b4dcf33d2a03122b76cf1465f3adbea04fcf068d3baee9"
BDG2_FILE = ROOT_DATA / "bdg2" / "bdg2_2016_2017_5sites.csv.gz"
BDG2_SHA256 = "211ba30d53505c63ae4be8dd312621b5890197a9a5245b5408ac544ce96f714c"
DEFAULT_Z0_M = 0.03  # open, flat terrain roughness length
CONDUCTOR_HEIGHT_M = 10.0  # reference height the static 0.61 m/s assumption is read at here


def height_correct(wind_ms, z_from_m: float, z_to_m: float, z0_m: float = DEFAULT_Z0_M):
    """Neutral log-law wind profile: v(z_to) = v(z_from) ln(z_to/z0) / ln(z_from/z0)."""
    return np.asarray(wind_ms, dtype=float) * np.log(z_to_m / z0_m) / np.log(z_from_m / z0_m)


def _verified_csv(path: Path, sha: str) -> pd.DataFrame:
    got = hashlib.sha256(path.read_bytes()).hexdigest()
    if got != sha:
        raise ValueError(f"{path}: sha256 {got} does not match pinned {sha}")
    return pd.read_csv(path)


def nsrdb_sites() -> pd.DataFrame:
    return pd.read_csv(ROOT_DATA / "nsrdb" / "sites.csv")


def bdg2_sites() -> pd.DataFrame:
    return pd.read_csv(ROOT_DATA / "bdg2" / "sites.csv")


def load_nsrdb(site_id: str, to_height_m: float | None = None, z0_m: float = DEFAULT_Z0_M):
    """NSRDB 2017, 30-minute. Reanalysis wind has no calm censoring, so calm is all False."""
    site = nsrdb_sites().set_index("site_id").loc[site_id]
    d = _verified_csv(NSRDB_FILE, NSRDB_SHA256)
    d = d[d.site_id == site_id].reset_index(drop=True)
    wind = d.wind_ms.to_numpy(float)
    height = float(site.anemometer_height_m)
    if to_height_m is not None:
        wind = height_correct(wind, height, to_height_m, z0_m)
        height = to_height_m
    df = pd.DataFrame({
        "time_utc": pd.to_datetime(d.time_utc).values.astype("datetime64[s]"),
        "ambient_c": d.ambient_c.to_numpy(float),
        "wind_ms": wind,
        "wind_dir_deg": d.wind_dir_deg.to_numpy(float),
        "ghi_wm2": d.ghi_wm2.to_numpy(float),
        "calm": False,
        "dir_unknown": False,
    })
    meta = {"site_id": site_id, "climate": site.climate, "latitude": float(site.latitude),
            "longitude": float(site.longitude), "elevation_m": float(site.elevation_m),
            "tz_hours": float(site.tz_hours), "anemometer_height_m": height,
            "weather_type": site.weather_type, "calm_threshold_ms": 0.0}
    return meta, df


def load_bdg2(site_id: str, year: int, max_gap_h: int = 3):
    """One local-standard-time year of BDG2 station weather on a full hourly grid.

    Temperature and wind-speed gaps up to `max_gap_h` hours are linearly interpolated;
    hours still missing are dropped. Cloud cover is carried to the nearest report within
    `max_gap_h`; hours with no report are treated as clear sky (maximum solar, the
    conservative side). GHI comes from the Kasten-Czeplak cloud model on IEEE 738's
    clear-sky flux. The source has no elevation, so sea-level air is assumed; static and
    hourly ratings share it.
    """
    from . import physics  # local import keeps weather importable without linerate

    site = bdg2_sites().set_index("site_id").loc[site_id]
    d = _verified_csv(BDG2_FILE, BDG2_SHA256)
    d = d[d.site_id == site_id].copy()
    d["time_utc"] = pd.to_datetime(d.time_utc)
    tz = int(site.tz_hours)
    start = pd.Timestamp(f"{year}-01-01") - pd.Timedelta(hours=tz)
    end = pd.Timestamp(f"{year + 1}-01-01") - pd.Timedelta(hours=tz)
    grid = pd.date_range(start, end, freq="1h", inclusive="left")
    d = d.set_index("time_utc").reindex(grid)
    reported_calm = d.wind_ms == 0.0
    for c in ("ambient_c", "wind_ms"):
        d[c] = d[c].interpolate(limit=max_gap_h, limit_area="inside")
    cloud = d.cloud_oktas.ffill(limit=max_gap_h).bfill(limit=max_gap_h)
    cloud_assumed_clear = cloud.isna()
    cloud = cloud.fillna(0.0)
    keep = d.ambient_c.notna() & d.wind_ms.notna()
    time = grid.values.astype("datetime64[s]")
    clear = physics.ieee_clear_sky_ghi(float(site.latitude), float(site.longitude), 0.0, time + np.timedelta64(30, "m"))
    ghi = physics.kasten_czeplak_ghi(clear, cloud.to_numpy(float))
    df = pd.DataFrame({
        "time_utc": (time + np.timedelta64(30, "m")),  # mid-hour, matching the EPW convention
        "ambient_c": d.ambient_c.to_numpy(float),
        "wind_ms": d.wind_ms.to_numpy(float),
        "wind_dir_deg": d.wind_dir_deg.fillna(0.0).to_numpy(float),
        "ghi_wm2": ghi,
        "calm": reported_calm.to_numpy(bool),
        "dir_unknown": (d.wind_dir_deg.isna() & (d.wind_ms > 0)).to_numpy(bool),
        "cloud_assumed_clear": cloud_assumed_clear.to_numpy(bool),
    })[keep.to_numpy()].reset_index(drop=True)
    meta = {"site_id": site_id, "metro": site.metro, "climate": site.climate, "year": year,
            "latitude": float(site.latitude), "longitude": float(site.longitude), "elevation_m": 0.0,
            "tz_hours": float(tz), "anemometer_height_m": float(site.anemometer_height_m),
            "weather_type": site.weather_type, "calm_threshold_ms": ASOS_CALM_THRESHOLD_MS,
            "hours_in_year": len(grid), "hours_kept": int(keep.sum())}
    return meta, df
