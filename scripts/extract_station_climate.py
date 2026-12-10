"""Seasonal rating-condition statistics for every US TMY3 file in two pinned clones.

Sources (weather files are not vendored; only these statistics are):
  NREL/EnergyPlus weather/ (EnergyPlus licence, BSD-3-Clause style)
  NREL/OpenStudio-HPXML weather/ (BSD-3-Clause)
Each USA_*_TMY3.epw file is read once (first clone wins on duplicates). Seasons follow the
EIA capacity definitions: summer June 1 to September 30, winter December 1 to February 28.

Per station:
  t_s_typ   mean of daily maximum dry bulb, summer days            ("typical summer peak afternoon")
  t_s_hot   99th percentile of summer hourly dry bulb               ("hot summer peak")
  t_w_typ   mean of daily minimum dry bulb, winter days             ("typical winter peak morning")
  t_w_cold  1st percentile of winter hourly dry bulb                ("cold winter peak")
  twb_*     mean wet bulb in the same hours (psychrolib, SI)
  t_s_mean, t_w_mean  seasonal mean dry bulb (proxy for once-through cooling water)

Usage: python scripts/extract_station_climate.py /path/to/EnergyPlus /path/to/OpenStudio-HPXML
Writes data/climate/tmy3_seasons.csv and data/climate/SOURCE.txt
"""

from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import psychrolib

ROOT = Path(__file__).resolve().parents[1]
SUMMER = (6, 7, 8, 9)
WINTER = (12, 1, 2)
psychrolib.SetUnitSystem(psychrolib.SI)


def read_epw(path: Path) -> tuple[dict, pd.DataFrame]:
    lines = path.read_text(errors="ignore").splitlines()
    h = lines[0].split(",")
    meta = {"city": h[1], "state": h[2], "wmo": h[5], "lat": float(h[6]), "lon": float(h[7]), "elev_m": float(h[9])}
    rows = [ln.split(",") for ln in lines[8:] if ln.strip()]
    df = pd.DataFrame({"month": [int(r[1]) for r in rows], "day": [int(r[2]) for r in rows],
                       "db": [float(r[6]) for r in rows], "dp": [float(r[7]) for r in rows],
                       "p": [float(r[9]) for r in rows]})
    if len(df) != 8760:
        raise ValueError(f"{path.name}: {len(df)} rows")
    df["dp"] = np.minimum(df.dp, df.db)
    df["wb"] = [psychrolib.GetTWetBulbFromTDewPoint(a, b, c) for a, b, c in zip(df.db, df.dp, df.p)]
    return meta, df


def season_stats(df: pd.DataFrame) -> dict:
    s = df[df.month.isin(SUMMER)]
    w = df[df.month.isin(WINTER)]
    s_day = s.groupby(["month", "day"])
    w_day = w.groupby(["month", "day"])
    s_max = s.loc[s_day.db.idxmax()]
    w_min = w.loc[w_day.db.idxmin()]
    hot = s[s.db >= s.db.quantile(0.99)]
    cold = w[w.db <= w.db.quantile(0.01)]
    return {"t_s_typ": s_max.db.mean(), "twb_s_typ": s_max.wb.mean(), "t_s_hot": s.db.quantile(0.99), "twb_s_hot": hot.wb.mean(),
            "t_w_typ": w_min.db.mean(), "twb_w_typ": w_min.wb.mean(), "t_w_cold": w.db.quantile(0.01), "twb_w_cold": cold.wb.mean(),
            "t_s_mean": s.db.mean(), "t_w_mean": w.db.mean()}


def main(*clones: str) -> None:
    seen, rows, prov = set(), [], []
    for c in clones:
        repo = Path(c)
        commit = subprocess.run(["git", "-C", c, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        url = subprocess.run(["git", "-C", c, "config", "--get", "remote.origin.url"], capture_output=True, text=True).stdout.strip()
        for f in sorted((repo / "weather").glob("USA_*_TMY3.epw")):
            if f.name in seen:
                continue
            seen.add(f.name)
            meta, df = read_epw(f)
            sha = hashlib.sha256(f.read_bytes()).hexdigest()
            rows.append({"station": f.name.removesuffix("_TMY3.epw"), **meta,
                         **{k: round(float(v), 2) for k, v in season_stats(df).items()}})
            prov.append(f"{url} {commit} weather/{f.name} sha256 {sha}")
    out = pd.DataFrame(rows).sort_values("station").reset_index(drop=True)
    out.to_csv(ROOT / "data" / "climate" / "tmy3_seasons.csv", index=False)
    (ROOT / "data" / "climate" / "SOURCE.txt").write_text(
        "Seasonal statistics computed by scripts/extract_station_climate.py from these TMY3 files (not vendored):\n"
        + "\n".join(prov) + "\n")
    print(len(out))
    print(out[["station", "t_s_typ", "t_s_hot", "t_w_typ", "t_w_cold", "twb_s_typ"]].to_string())


if __name__ == "__main__":
    main(*sys.argv[1:])
