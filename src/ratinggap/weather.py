"""Track 2: hourly weather in one schema, with real and modeled kept apart.

The only weather this repo ships with is the three Typical Meteorological Year
files that the pvlib package (BSD-3) distributes as sample data:

* Greensboro, NC (TMY3, USAF 723170): humid subtropical, inland
* Miami, FL (TMY2, WBAN 12839): tropical, coastal
* Sand Point, AK (TMY3, USAF 703165): subarctic, maritime, windy

A TMY is 12 real calendar months, each picked from a different measured year as
the most "typical" month, then spliced. Every hour is a real observation or a
documented gap fill, but the year as a whole under-represents extremes. That
matters for this repo, because the error we care about lives in the tails, so
every result says "typical year" and Track 8 discusses what that hides.

Schema (one row per hour, 8760 rows):

    t_air_c, wind_ms, wind_dir_deg, ghi, dni, dhi, zenith_deg, sun_azimuth_deg,
    month, day_of_year, hour, day, source_year, wind_measured (bool), temp_measured (bool)

`wind_measured` / `temp_measured` come from the TMY source flags so the
analysis can say how much of the result rests on gap-filled hours.

A loader for raw NOAA ISD hourly files is provided (`load_isd_csv`) so the
whole pipeline can be rerun on any station-year downloaded separately; that
data is not redistributed here.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Station:
    key: str
    name: str
    latitude: float
    longitude: float
    altitude_m: float
    tz_hours: float
    climate: str


def _pvlib_data_dir() -> str:
    import pvlib

    return os.path.join(os.path.dirname(pvlib.__file__), "data")


# TMY3 source flags for meteorological fields: "A" = measured (TD3282/3280),
# "B"-"D" = measured from other networks, "E" = modeled/estimated, "F" = gap filled.
_TMY3_MEASURED = {"A", "B", "C", "D"}


def _solar_position(index: pd.DatetimeIndex, lat: float, lon: float, alt: float):
    import pvlib

    # TMY timestamps label the end of the hour; use the middle of the hour.
    mid = index - pd.Timedelta(minutes=30)
    sp = pvlib.solarposition.get_solarposition(mid, lat, lon, altitude=alt)
    return sp["apparent_zenith"].to_numpy(), sp["azimuth"].to_numpy()


def _finish(df: pd.DataFrame, st: Station) -> pd.DataFrame:
    zen, az = _solar_position(df.index, st.latitude, st.longitude, st.altitude_m)
    df["zenith_deg"] = zen
    df["sun_azimuth_deg"] = az
    local = df.index - pd.Timedelta(minutes=30)
    df["month"] = local.month
    df["day_of_year"] = local.dayofyear
    df["hour"] = local.hour
    # Stable day index 0..364 for block bootstrap (TMY years differ month to month).
    df["day"] = np.arange(len(df)) // 24
    # Each TMY month comes from one source year; keep it, because instruments
    # (and how they report light wind as calm) changed across those years.
    df["source_year"] = local.year
    df.attrs["station"] = st
    df.attrs["source"] = "measured (TMY, typical-year composite)"
    return df


def load_tmy3(filename: str, key: str, climate: str) -> pd.DataFrame:
    import pvlib

    raw, meta = pvlib.iotools.read_tmy3(os.path.join(_pvlib_data_dir(), filename), map_variables=True)
    st = Station(key, meta["Name"].strip('"').title(), meta["latitude"], meta["longitude"],
                 meta["altitude"], meta["TZ"], climate)
    df = pd.DataFrame(index=raw.index)
    df["t_air_c"] = raw["temp_air"].astype(float)
    df["wind_ms"] = raw["wind_speed"].astype(float)
    df["wind_dir_deg"] = raw["wind_direction"].astype(float)
    df["ghi"] = raw["ghi"].astype(float)
    df["dni"] = raw["dni"].astype(float)
    df["dhi"] = raw["dhi"].astype(float)
    df["wind_measured"] = raw["Wspd source"].astype(str).isin(_TMY3_MEASURED).to_numpy()
    df["temp_measured"] = raw["Dry-bulb source"].astype(str).isin(_TMY3_MEASURED).to_numpy()
    return _finish(df, st)


def load_tmy2(filename: str, key: str, climate: str) -> pd.DataFrame:
    import pvlib

    raw, meta = pvlib.iotools.read_tmy2(os.path.join(_pvlib_data_dir(), filename))
    st = Station(key, meta["City"].title(), meta["latitude"], meta["longitude"],
                 float(meta["altitude"]), float(meta["TZ"]), climate)
    # pvlib labels TMY2 rows by the start of the hour (it subtracts 1 from the
    # file's 1-24 hour field), while TMY3 rows carry the end of the hour. Shift
    # TMY2 to hour-ending so both formats share one convention downstream.
    df = pd.DataFrame(index=raw.index + pd.Timedelta(hours=1))
    df["t_air_c"] = raw["DryBulb"].astype(float).to_numpy() / 10.0
    df["wind_ms"] = raw["Wspd"].astype(float).to_numpy() / 10.0
    df["wind_dir_deg"] = raw["Wdir"].astype(float).to_numpy()
    df["ghi"] = raw["GHI"].astype(float).to_numpy()
    df["dni"] = raw["DNI"].astype(float).to_numpy()
    df["dhi"] = raw["DHI"].astype(float).to_numpy()
    # TMY2 source flags: "A" measured, "B"-"E" derived/modeled, "?" missing.
    df["wind_measured"] = raw["WspdSource"].astype(str).eq("A").to_numpy()
    df["temp_measured"] = raw["DryBulbSource"].astype(str).eq("A").to_numpy()
    return _finish(df, st)


def load_station(key: str) -> pd.DataFrame:
    if key == "greensboro":
        return load_tmy3("723170TYA.CSV", "greensboro", "humid subtropical, inland")
    if key == "miami":
        return load_tmy2("12839.tm2", "miami", "tropical, coastal")
    if key == "sandpoint":
        return load_tmy3("703165TY.csv", "sandpoint", "subarctic maritime, windy")
    raise KeyError(key)


STATIONS = ("greensboro", "miami", "sandpoint")


def load_all() -> dict[str, pd.DataFrame]:
    return {k: load_station(k) for k in STATIONS}


def load_isd_csv(path: str, station: Station) -> pd.DataFrame:
    """Load a NOAA ISD 'global-hourly' CSV (downloaded separately) into the schema.

    Irradiance is not in ISD, so dni/dhi/ghi are filled with zeros and the
    `solar_measured` attribute is False; pair with a clear-sky or satellite
    irradiance source before drawing conclusions about daytime hours.
    """
    raw = pd.read_csv(path, low_memory=False)
    t = pd.to_datetime(raw["DATE"], utc=True)
    tmp = raw["TMP"].str.split(",", expand=True)
    wnd = raw["WND"].str.split(",", expand=True)
    temp = pd.to_numeric(tmp[0], errors="coerce").where(lambda s: s != 9999) / 10.0
    wdir = pd.to_numeric(wnd[0], errors="coerce").where(lambda s: s != 999)
    wspd = pd.to_numeric(wnd[3], errors="coerce").where(lambda s: s != 9999) / 10.0
    df = pd.DataFrame({"t_air_c": temp.values, "wind_ms": wspd.values,
                       "wind_dir_deg": wdir.values}, index=t)
    df = df.resample("1h").mean().interpolate(limit=3).dropna()
    df["ghi"] = df["dni"] = df["dhi"] = 0.0
    df["wind_measured"] = True
    df["temp_measured"] = True
    out = _finish(df, station)
    out.attrs["solar_measured"] = False
    return out
