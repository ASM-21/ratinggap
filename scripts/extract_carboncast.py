"""Extract hourly load proxies and regional temperature for three balancing authorities.

Source: https://github.com/carbonfirst/CarbonCast at commit 12d6989beb30d2d1a48ea8ef8c0c83745d4dac9d
(Apache-2.0; generation data originally from EIA Form 930, weather from NOAA GFS).

  data/{BA}/{BA}_direct_emissions.csv                       hourly generation by fuel, UTC, 2020-2021
  data/{BA}/weather_data/{BA}_aggregated_weather_data.csv   regional mean 2 m temperature [K], UTC

The load proxy is total in-region generation, which equals load only net of interchange:
close for ERCOT, rougher for FPL, and poor for CAISO (large imports). Both columns are written
to data/carboncast/load_temp_2020_2021.csv.gz.

    python scripts/extract_carboncast.py path/to/CarbonCast
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "carboncast"
BAS = ("ERCO", "FPL", "CISO")
FUELS = ("coal", "nat_gas", "nuclear", "oil", "hydro", "solar", "wind", "other", "biomass", "geothermal", "unknown")


def main(repo: str) -> None:
    repo = Path(repo)
    frames, shas = [], []
    for ba in BAS:
        gen_p = repo / "data" / ba / f"{ba}_direct_emissions.csv"
        wx_p = repo / "data" / ba / "weather_data" / f"{ba}_aggregated_weather_data.csv"
        for p in (gen_p, wx_p):
            shas.append(f"{p.relative_to(repo)} sha256 {hashlib.sha256(p.read_bytes()).hexdigest()}")
        g = pd.read_csv(gen_p)
        fuels = [c for c in g.columns if c in FUELS]
        g = pd.DataFrame({"time_utc": pd.to_datetime(g["UTC time"]), "gen_mw": g[fuels].sum(axis=1)})
        w = pd.read_csv(wx_p)
        tcol = "datetime" if "datetime" in w.columns else "UTC time"  # header differs between BAs
        w = pd.DataFrame({"time_utc": pd.to_datetime(w[tcol]), "temp_c": w.forecast_avg_temperature_wMean - 273.15})
        n_dup = int(w.time_utc.duplicated().sum())
        w = w.groupby("time_utc", as_index=False).temp_c.mean()  # source repeats timestamps; values are averaged
        shas.append(f"{ba} weather: {n_dup} repeated timestamps averaged")
        d = g.merge(w, on="time_utc", how="inner")
        d.insert(0, "ba", ba)
        frames.append(d)
    OUT.mkdir(parents=True, exist_ok=True)
    pd.concat(frames).to_csv(OUT / "load_temp_2020_2021.csv.gz", index=False, float_format="%.3f",
                             compression={"method": "gzip", "mtime": 0})
    (OUT / "SOURCE.txt").write_text(
        "carbonfirst/CarbonCast at commit 12d6989beb30d2d1a48ea8ef8c0c83745d4dac9d (Apache-2.0)\n"
        + "\n".join(shas) + "\nExtracted by scripts/extract_carboncast.py. Generation summed across fuels.\n")
    print("wrote", OUT / "load_temp_2020_2021.csv.gz")


if __name__ == "__main__":
    main(sys.argv[1])
