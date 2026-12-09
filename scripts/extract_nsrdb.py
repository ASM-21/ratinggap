"""Extract the NSRDB 2017 SURFRAD-site subset used here from NREL/rex test data.

Source: https://github.com/NREL/rex/blob/2cb49cfb85c29f8de6d44be3a6dc514bc3b415fb/tests/data/nsrdb/nsrdb_surfrad_2017.h5
(BSD-3-Clause repository; NSRDB data produced by NREL). The file holds 9 locations at
30-minute resolution. One column is dropped under this repo's employer-distance rule,
identified by coordinates; it is also corrupted (its wind averages about 0.2 m/s after
scaling, roughly ten times too low).

    python scripts/extract_nsrdb.py path/to/nsrdb_surfrad_2017.h5
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import h5py
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "nsrdb"
SOURCE_SHA256 = "3992849431cee40131566ffc2283bb0368a0a8ceeb0a74753b632f0a81e77507"
EXCLUDE_COORDS = [(40.73, -77.94)]  # employer-distance exclusion, by coordinates
SITE_IDS = {  # SURFRAD station each NSRDB pixel sits on, and the climate role it plays here
    (36.61, -116.02): ("desert_rock_nv", "hot-dry"),
    (39.73, -105.18): ("golden_co", "mountain"),
    (40.13, -105.22): ("table_mountain_co", "mountain"),
    (48.29, -105.10): ("fort_peck_mt", "cold"),
    (36.61, -97.50): ("lamont_ok", "windy-plains"),
    (43.73, -96.62): ("sioux_falls_sd", "cold"),
    (34.25, -89.86): ("goodwin_creek_ms", "hot-humid"),
    (40.05, -88.38): ("bondville_il", "midwest"),
}


def main(h5_path: str) -> None:
    raw = Path(h5_path).read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if sha != SOURCE_SHA256:
        raise SystemExit(f"sha256 mismatch: {sha}")
    with h5py.File(h5_path, "r") as f:
        meta = f["meta"][...]
        time = pd.to_datetime([t.decode() for t in f["time_index"][...]]).values.astype("datetime64[s]")

        def var(name):
            a = f[name]
            return a[...].astype(float) / float(a.attrs.get("psm_scale_factor", 1.0))

        ta, ws, wd, ghi, cs = (var(k) for k in ("air_temperature", "wind_speed", "wind_direction", "ghi", "clearsky_ghi"))
    frames, sites = [], []
    for i, m in enumerate(meta):
        key = (round(float(m["latitude"]), 2), round(float(m["longitude"]), 2))
        if key in EXCLUDE_COORDS:
            continue
        sid, climate = SITE_IDS[key]
        sites.append({"site_id": sid, "climate": climate, "latitude": key[0], "longitude": key[1],
                      "elevation_m": float(m["elevation"]), "tz_hours": int(m["timezone"]),
                      "anemometer_height_m": 2.0, "weather_type": "NSRDB PSM 2017 actual year (MERRA-2 wind at 2 m)"})
        frames.append(pd.DataFrame({"time_utc": time, "site_id": sid, "ambient_c": ta[:, i], "wind_ms": ws[:, i],
                                    "wind_dir_deg": wd[:, i], "ghi_wm2": ghi[:, i], "clearsky_ghi_wm2": cs[:, i]}))
    OUT.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(sites).to_csv(OUT / "sites.csv", index=False)
    pd.concat(frames).to_csv(OUT / "nsrdb_2017_8sites.csv.gz", index=False, float_format="%.2f",
                             compression={"method": "gzip", "mtime": 0})
    (OUT / "SOURCE.txt").write_text(
        "NREL/rex tests/data/nsrdb/nsrdb_surfrad_2017.h5 at commit 2cb49cfb85c29f8de6d44be3a6dc514bc3b415fb\n"
        f"sha256 {sha}\nExtracted by scripts/extract_nsrdb.py; one column dropped (see script).\n")
    print(f"wrote {len(sites)} sites, sha256 {sha}")


if __name__ == "__main__":
    main(sys.argv[1])
