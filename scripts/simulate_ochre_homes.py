"""Simulate small groups of homes with NREL OCHRE for the transformer track (track 2b).

Runs in its own environment (OCHRE pins numpy 1.x and Python < 3.13):
    python3.12 -m venv venv_ochre && venv_ochre/bin/pip install -e /path/to/OCHRE   (commit below)
    PYTHONPATH=stubs venv_ochre/bin/python scripts/simulate_ochre_homes.py /path/to/OCHRE
`stubs/` holds an empty `tkinter` package, because OCHRE imports its GUI module at import time.

Design (one ResStock sample house, bldg0112631, shipped with OCHRE under BSD-3-Clause):
  scenarios   gas_ac       baseline: gas furnace, central AC, gas water heater           (up00)
              heat_pump    air-source heat pump with resistance backup, heat-pump water heater (up11)
              heat_pump_ev up11 plus a battery-electric car on Level 2 charging (OCHRE EV model, 250 mi)
  climates    six TMY3 files from data/weather (the house is moved; nothing else about it changes)
  sizing      HVAC capacities scaled from the Denver sizing in the HPXML by the local design temperature
              difference: cooling by (T99 summer - 24 C), never below the Denver size (cooling loads carry
              solar, internal and latent parts that do not shrink with a milder design day), heating by
              (21 C - T1 winter), using data/climate/tmy3_seasons.csv; the heat pump takes the larger of
              its scaled cooling and heating needs, and backup scales with heating. Then any group in which a
              home misses its heating or cooling setpoint by more than UNMET_TOL degree-hours in the year
              has that capacity raised 25% and is run again, up to MAX_ROUNDS times
  diversity   six homes per group: occupant schedule shifted by 7k days (weekday pattern kept),
              constant heating setpoints 19.5 to 22 C and cooling setpoints 23 to 26 C, OCHRE seed k
Outputs data/ochre/feeder_loads.npz (15-minute sums over the six homes) and data/ochre/homes.csv
"""

from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OCHRE_COMMIT = "0bf050355048a92301ece3122f8e5043889ad81c"
CLIMATES = {
    "duluth": "USA_MN_Duluth.Intl.AP.727450",
    "denver": "USA_CO_Denver.Intl.AP.725650",
    "oklahoma_city": "USA_OK_Oklahoma.City-Will.Rogers.World.AP.723530",
    "houston": "USA_TX_Houston-Bush.Intercontinental.AP.722430",
    "phoenix": "USA_AZ_Phoenix-Sky.Harbor.Intl.AP.722780",
    "san_francisco": "USA_CA_San.Francisco.Intl.AP.724940",
}
SIZING_REFERENCE = "denver"
UNMET_TOL_C_HOURS = 20.0
STEP_UP = 1.25
MAX_ROUNDS = 5
SCENARIOS = ("gas_ac", "heat_pump", "heat_pump_ev")
N_HOMES = 6
HEAT_SP = (20.0, 21.0, 19.5, 22.0, 20.5, 21.5)
COOL_SP = (24.0, 25.0, 23.0, 26.0, 24.5, 23.5)
BTU_H_TO_W = 0.29307107
# capacities in the two HPXML files, Btu/h (dataSource='software')
UP00 = {"furnace": 47055.0, "ac": 17453.0}
UP11 = {"hp": 31344.0, "backup": 39937.0}
COLUMNS = {"total_kw": "Total Electric Power (kW)", "total_kvar": "Total Reactive Power (kVAR)",
           "heat_kw": "HVAC Heating Electric Power (kW)", "cool_kw": "HVAC Cooling Electric Power (kW)",
           "ev_kw": "EV Electric Power (kW)", "wh_kw": "Water Heating Electric Power (kW)"}


def scales(climate: pd.DataFrame, cid: str) -> tuple[float, float]:
    c, r = climate.loc[CLIMATES[cid]], climate.loc[CLIMATES[SIZING_REFERENCE]]
    cool = max((c.t_s_hot - 24.0) / (r.t_s_hot - 24.0), 1.0)
    heat = (21.0 - c.t_w_cold) / (21.0 - r.t_w_cold)
    return float(cool), float(heat)


def equipment(scenario: str, cool: float, heat: float, k: int, cool_mult: float = 1.0, heat_mult: float = 1.0) -> dict:
    cool, heat = cool * cool_mult, heat * heat_mult
    if scenario == "gas_ac":
        return {"HVAC Heating": {"Capacity (W)": UP00["furnace"] * heat * BTU_H_TO_W, "Setpoint Temperature (C)": HEAT_SP[k]},
                "HVAC Cooling": {"Capacity (W)": UP00["ac"] * cool * BTU_H_TO_W, "Setpoint Temperature (C)": COOL_SP[k]}}
    hp_btu = max(UP00["ac"] * cool, UP11["hp"] * heat)
    eq = {"HVAC Heating": {"Capacity (W)": hp_btu * BTU_H_TO_W, "Backup Capacity (W)": UP11["backup"] * heat * BTU_H_TO_W,
                           "Setpoint Temperature (C)": HEAT_SP[k]},
          "HVAC Cooling": {"Capacity (W)": hp_btu * BTU_H_TO_W, "Setpoint Temperature (C)": COOL_SP[k]}}
    if scenario == "heat_pump_ev":
        eq["EV"] = {"vehicle_type": "BEV", "charging_level": "Level 2", "range": 250}
    return eq


def run_one(job: dict) -> dict:
    from ochre import Dwelling  # imported here so the parent process stays light
    out_dir = Path(job["tmp"]) / f"{job['scenario']}_{job['climate']}_{job['k']}"
    out_dir.mkdir(parents=True, exist_ok=True)
    d = Dwelling(name=out_dir.name, start_time=dt.datetime(2018, 1, 1), time_res=dt.timedelta(minutes=15),
                 duration=dt.timedelta(days=365), initialization_time=dt.timedelta(days=7), seed=job["k"],
                 hpxml_file=job["hpxml"], hpxml_schedule_file=job["schedule"], weather_file=job["epw"],
                 Equipment=job["equipment"], output_path=str(out_dir), verbosity=6, save_results=False)
    df, metrics, _ = d.simulate()
    series = {k: df[v].to_numpy(np.float64) if v in df.columns else np.zeros(len(df)) for k, v in COLUMNS.items()}
    m = dict(metrics) if hasattr(metrics, "items") else {}
    return {"job": {k: v for k, v in job.items() if k in ("scenario", "climate", "k")}, "series": series,
            "annual_kwh": float(series["total_kw"].sum() * 0.25), "peak_kw": float(series["total_kw"].max()),
            "unmet_heat_ch": float(m.get("Unmet Heating Load (C-hours)", np.nan)),
            "unmet_cool_ch": float(m.get("Unmet Cooling Load (C-hours)", np.nan)),
            "heat_cap_w": job["equipment"]["HVAC Heating"]["Capacity (W)"],
            "cool_cap_w": job["equipment"]["HVAC Cooling"]["Capacity (W)"]}


def main(ochre_repo: str) -> None:
    repo = Path(ochre_repo)
    commit = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    if commit != OCHRE_COMMIT:
        raise SystemExit(f"OCHRE commit {commit} is not the pinned {OCHRE_COMMIT}")
    inputs = repo / "ochre" / "defaults" / "Input Files"
    climate = pd.read_csv(ROOT / "data" / "climate" / "tmy3_seasons.csv").set_index("station")
    tmp = Path(tempfile.mkdtemp(prefix="ochre_"))
    sched = pd.read_csv(inputs / "bldg0112631_schedule.csv")
    sched_files = []
    for k in range(N_HOMES):
        f = tmp / f"schedule_shift_{7 * k}d.csv"
        pd.DataFrame(np.roll(sched.to_numpy(), -7 * k * 96, axis=0), columns=sched.columns).to_csv(f, index=False)
        sched_files.append(str(f))
    epws, jobs = {}, []
    for cid, station in CLIMATES.items():
        src = ROOT / "data" / "weather" / f"{station}_TMY3.epw.gz"
        epw = tmp / f"{cid}.epw"
        with gzip.open(src, "rb") as a, open(epw, "wb") as b:
            shutil.copyfileobj(a, b)
        epws[cid] = hashlib.sha256(src.read_bytes()).hexdigest()
        cool, heat = scales(climate, cid)
        for s in SCENARIOS:
            hpxml = inputs / ("bldg0112631-up00.xml" if s == "gas_ac" else "bldg0112631-up11.xml")
            for k in range(N_HOMES):
                jobs.append({"scenario": s, "climate": cid, "k": k, "hpxml": str(hpxml), "schedule": sched_files[k],
                             "epw": str(epw), "equipment": equipment(s, cool, heat, k), "tmp": str(tmp),
                             "cool_scale": cool, "heat_scale": heat})
    mult = {(j["scenario"], j["climate"]): {"cool": 1.0, "heat": 1.0, "rounds": 1} for j in jobs}
    done: dict[tuple, dict] = {}
    todo = jobs
    with Pool(int(sys.argv[2]) if len(sys.argv) > 2 else 2) as pool:
        for rnd in range(MAX_ROUNDS):
            for j, r in zip(todo, pool.map(run_one, todo, chunksize=1)):
                done[(j["scenario"], j["climate"], j["k"])] = {"job": j, "res": r}
            todo = []
            for key, m in mult.items():
                grp = [v["res"] for k2, v in done.items() if k2[:2] == key]
                cool_bad = max(r["unmet_cool_ch"] for r in grp) > UNMET_TOL_C_HOURS
                heat_bad = max(r["unmet_heat_ch"] for r in grp) > UNMET_TOL_C_HOURS
                if not (cool_bad or heat_bad) or rnd == MAX_ROUNDS - 1:
                    continue
                if key[0] == "gas_ac":
                    m["cool"] *= STEP_UP if cool_bad else 1.0
                    m["heat"] *= STEP_UP if heat_bad else 1.0
                else:  # one heat pump serves both modes
                    m["cool"] *= STEP_UP
                    m["heat"] *= STEP_UP
                m["rounds"] += 1
                for j in jobs:
                    if (j["scenario"], j["climate"]) == key:
                        jj = dict(j, equipment=equipment(j["scenario"], j["cool_scale"], j["heat_scale"], j["k"],
                                                         m["cool"], m["heat"]))
                        todo.append(jj)
            print(f"round {rnd + 1}: rerunning {len(todo)} homes", flush=True)
            if not todo:
                break
    jobs = [done[k]["job"] for k in sorted(done)]
    results = [done[k]["res"] for k in sorted(done)]
    arrays, homes = {}, []
    for (s, cid) in {(r["job"]["scenario"], r["job"]["climate"]) for r in results}:
        grp = [r for r in results if r["job"]["scenario"] == s and r["job"]["climate"] == cid]
        for key in COLUMNS:
            arrays[f"{s}|{cid}|{key}"] = np.round(sum(r["series"][key] for r in grp), 3).astype(np.float32)
    for r, j in zip(results, jobs):
        homes.append({**r["job"], "annual_kwh": round(r["annual_kwh"], 1), "peak_kw": round(r["peak_kw"], 3),
                      "unmet_heat_c_hours": r["unmet_heat_ch"], "unmet_cool_c_hours": r["unmet_cool_ch"],
                      "heat_capacity_w": round(r["heat_cap_w"]), "cool_capacity_w": round(r["cool_cap_w"]),
                      "cool_scale": round(j["cool_scale"], 3), "heat_scale": round(j["heat_scale"], 3),
                      "cool_mult": mult[(j["scenario"], j["climate"])]["cool"],
                      "heat_mult": mult[(j["scenario"], j["climate"])]["heat"],
                      "sizing_rounds": mult[(j["scenario"], j["climate"])]["rounds"]})
    out = ROOT / "data" / "ochre"
    out.mkdir(exist_ok=True)
    np.savez_compressed(out / "feeder_loads.npz", **arrays)
    pd.DataFrame(homes).sort_values(["scenario", "climate", "k"]).to_csv(out / "homes.csv", index=False)
    hashes = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(inputs.glob("bldg0112631*"))}
    (out / "SOURCE.txt").write_text(
        f"Simulated with NREL OCHRE (https://github.com/NREL/OCHRE, BSD-3-Clause) at commit {OCHRE_COMMIT}, "
        f"version 0.9.2, by scripts/simulate_ochre_homes.py.\nOCHRE input files used (from ochre/defaults/Input Files):\n"
        + "\n".join(f"  {k} sha256 {v}" for k, v in hashes.items())
        + "\nWeather (data/weather, gzipped):\n" + "\n".join(f"  {c} sha256 {v}" for c, v in epws.items())
        + f"\nfeeder_loads.npz sha256 {hashlib.sha256((out / 'feeder_loads.npz').read_bytes()).hexdigest()}\n"
        + "Arrays: '<scenario>|<climate>|<series>' at 15-minute resolution from 2018-01-01 00:00 local standard time, "
          "summed over six homes, kW or kVAR.\n"
        + "Design: " + json.dumps({"scenarios": SCENARIOS, "climates": CLIMATES, "n_homes": N_HOMES,
                                   "heating_setpoints_c": HEAT_SP, "cooling_setpoints_c": COOL_SP,
                                   "sizing_reference": SIZING_REFERENCE, "unmet_tolerance_c_hours": UNMET_TOL_C_HOURS,
                                   "step_up": STEP_UP, "max_rounds": MAX_ROUNDS}) + "\n")
    shutil.rmtree(tmp, ignore_errors=True)
    print(len(results), "runs")


if __name__ == "__main__":
    main(sys.argv[1])
