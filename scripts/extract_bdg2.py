"""Extract five Building Data Genome 2 weather sites (2016-2017 actual years).

Source: https://github.com/buds-lab/building-data-genome-project-2 at commit
9b97ccbe90096aff42ed4fd6493bf7ae692d7118, data/weather/weather.csv (Git LFS) and
data/metadata/metadata.csv. Licence CC BY-SA 4.0: the extracted subset keeps that licence
(LICENSES/BDG2-CC-BY-SA-4.0.txt). Weather is hourly NOAA ISD station data in local
standard time; timestamps are converted to UTC with the standard offset.

Sites kept: anonymized BDG2 sites whose coordinates place them near Berkeley CA, Austin TX,
Tempe AZ, Minneapolis MN and Orlando FL. Sites in grid regions this repo excludes, and
sites without coordinates, are not extracted.

    python scripts/extract_bdg2.py path/to/weather.csv path/to/metadata.csv
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "bdg2"
KEEP = {  # BDG2 site_id: (our id, metro, climate, UTC offset of local standard time)
    "Fox": ("tempe_az", "Tempe AZ", "hot-dry", -7),
    "Panther": ("orlando_fl", "Orlando FL", "hot-humid", -5),
    "Bull": ("austin_tx", "Austin TX", "hot-humid", -6),
    "Hog": ("minneapolis_mn", "Minneapolis MN", "cold", -6),
    "Bear": ("berkeley_ca", "Berkeley CA", "coastal", -8),
}


def main(weather_csv: str, metadata_csv: str) -> None:
    w = pd.read_csv(weather_csv, parse_dates=["timestamp"])
    m = pd.read_csv(metadata_csv)
    sha = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in (weather_csv, metadata_csv)}
    frames, sites = [], []
    for bdg, (sid, metro, climate, tz) in KEEP.items():
        mm = m[m.site_id == bdg].iloc[0]
        sites.append({"site_id": sid, "bdg2_site": bdg, "metro": metro, "climate": climate,
                      "latitude": round(float(mm.lat), 3), "longitude": round(float(mm.lng), 3),
                      "tz_hours": tz, "anemometer_height_m": 10.0,
                      "weather_type": "NOAA ISD station via BDG2, actual years 2016-2017"})
        d = w[w.site_id == bdg].copy()
        d["time_utc"] = (d.timestamp - pd.to_timedelta(tz, unit="h")).values.astype("datetime64[s]")
        frames.append(pd.DataFrame({"time_utc": d.time_utc, "site_id": sid, "ambient_c": d.airTemperature,
                                    "wind_ms": d.windSpeed, "wind_dir_deg": d.windDirection,
                                    "cloud_oktas": d.cloudCoverage}))
    OUT.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(sites).to_csv(OUT / "sites.csv", index=False)
    pd.concat(frames).to_csv(OUT / "bdg2_2016_2017_5sites.csv.gz", index=False,
                             compression={"method": "gzip", "mtime": 0})
    (OUT / "SOURCE.txt").write_text(
        "buds-lab/building-data-genome-project-2 at commit 9b97ccbe90096aff42ed4fd6493bf7ae692d7118\n"
        + "".join(f"{Path(p).name} sha256 {h}\n" for p, h in sha.items())
        + "Licence: CC BY-SA 4.0 (LICENSES/BDG2-CC-BY-SA-4.0.txt). Extracted by scripts/extract_bdg2.py.\n")
    print("wrote", len(sites), "sites")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
