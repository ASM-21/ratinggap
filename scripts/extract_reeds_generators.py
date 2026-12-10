"""Extract operating generator units with summer, winter and nameplate capacity.

Source: NREL ReEDS-2.0 (BSD-3-Clause), inputs/capacity_exogenous/ReEDS_generator_database_final_EIA-NEMS.csv,
a unit database ReEDS builds from EIA-NEMS, which carries EIA-860 net summer and net winter
capacity. Read from a clone at a pinned commit; the source file's SHA-256 is checked.

Kept: operating units only ("(OP) Operating") and the columns this track uses. Plant names are
dropped (not needed), and units in one state are dropped under this repo's employer-distance rule.

Usage: python scripts/extract_reeds_generators.py /path/to/ReEDS_generator_database_final_EIA-NEMS.csv
Writes data/generators/units.csv.gz and data/generators/SOURCE.txt
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
REEDS_COMMIT = "2f583ff5af61b36b0bed43a2deb6a2c1a1104650"
SOURCE_SHA256 = "c1db23c1091e91646d2822f239a7f19650e40c054cb857187ef39599c160a225"
EXCLUDED_STATES = ("PA",)  # employer-distance exclusion, by state
COLUMNS = {
    "Unique ID": "unit_key", "T_PID": "plant_id", "T_UID": "unit_id", "TSTATE": "state",
    "T_LAT": "lat", "T_LONG": "lon", "tech": "reeds_tech", "EFDcd": "efd_code", "Description": "description",
    "StartYear": "start_year", "TC_NP": "nameplate_mw", "summer_power_capacity_MW": "summer_mw",
    "TC_WIN": "winter_mw", "ctt": "cooling_tech", "wst": "water_source",
}


def main(src: str) -> None:
    raw = Path(src).read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if sha != SOURCE_SHA256:
        raise SystemExit(f"source hash {sha} does not match the pinned file")
    d = pd.read_csv(src, low_memory=False)
    d = d[d.status.astype(str).str.startswith("(OP)")]
    d = d[list(COLUMNS)].rename(columns=COLUMNS)
    for c in ("state", "efd_code", "description", "cooling_tech", "water_source"):
        d[c] = d[c].astype(str).str.strip()
    n_all = len(d)
    d = d[~d.state.isin(EXCLUDED_STATES)].sort_values("unit_key").reset_index(drop=True)
    out = ROOT / "data" / "generators" / "units.csv.gz"
    d.to_csv(out, index=False, compression={"method": "gzip", "mtime": 0})
    out_sha = hashlib.sha256(out.read_bytes()).hexdigest()
    (ROOT / "data" / "generators" / "SOURCE.txt").write_text(
        "Source: NREL ReEDS-2.0 (https://github.com/NREL/ReEDS-2.0), BSD-3-Clause, commit "
        f"{REEDS_COMMIT}\nFile: inputs/capacity_exogenous/ReEDS_generator_database_final_EIA-NEMS.csv\n"
        f"Source SHA-256: {sha}\n"
        "ReEDS builds this table from the EIA-NEMS unit database; net summer and net winter capacity are EIA-860 values.\n"
        f"Kept: status '(OP) Operating' ({n_all} units), then dropped {n_all - len(d)} units in "
        f"{', '.join(EXCLUDED_STATES)} under the employer-distance rule, leaving {len(d)} units. Plant names dropped.\n"
        f"Columns renamed: {COLUMNS}\n"
        f"Output: units.csv.gz SHA-256 {out_sha}\n")
    print(len(d), out_sha)


if __name__ == "__main__":
    main(sys.argv[1])
