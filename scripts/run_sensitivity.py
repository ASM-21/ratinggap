"""Sobol indices of the static-rating unsafe share over the analyst's choices.

Three sites: Tempe 2017 and Orlando 2016 (station data, calm and missing-direction choices
matter) and Goodwin Creek MS 2017 (reanalysis, no calms, so those two indices must be zero:
a built-in check that the decomposition is not inventing sensitivity).

    python scripts/run_sensitivity.py [N]     # N = base sample size, default 128
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
from SALib.analyze import sobol
from SALib.sample import sobol as sobol_sample

from ratinggap import sensitivity, weather

ROOT = Path(__file__).resolve().parents[1]
SEED = 20261210


def sites():
    yield "tempe_az_2017", *weather.load_bdg2("tempe_az", 2017)
    yield "orlando_fl_2016", *weather.load_bdg2("orlando_fl", 2016)
    yield "goodwin_creek_ms_2017", *weather.load_nsrdb("goodwin_creek_ms")


def main(n: int) -> None:
    X = sobol_sample.sample(sensitivity.PROBLEM, n, calc_second_order=False, seed=SEED)
    out, samples = {}, {}
    for name, meta, df in sites():
        t0 = time.time()
        Y = np.array([sensitivity.unsafe_share(meta, df, x) for x in X])
        Si = sobol.analyze(sensitivity.PROBLEM, Y, calc_second_order=False, seed=SEED)
        out[name] = {
            "n_runs": int(len(Y)),
            "unsafe_mean": float(Y.mean()), "unsafe_p05": float(np.quantile(Y, 0.05)),
            "unsafe_p95": float(np.quantile(Y, 0.95)), "unsafe_min": float(Y.min()), "unsafe_max": float(Y.max()),
            "S1": dict(zip(sensitivity.PROBLEM["names"], map(float, Si["S1"]))),
            "S1_conf": dict(zip(sensitivity.PROBLEM["names"], map(float, Si["S1_conf"]))),
            "ST": dict(zip(sensitivity.PROBLEM["names"], map(float, Si["ST"]))),
            "ST_conf": dict(zip(sensitivity.PROBLEM["names"], map(float, Si["ST_conf"]))),
        }
        samples[name] = Y
        print(name, f"{time.time() - t0:.0f}s", json.dumps({k: round(v, 3) for k, v in out[name]["ST"].items()}), flush=True)
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "sensitivity_sobol.json").write_text(
        json.dumps({"N": n, "seed": SEED, "problem": sensitivity.PROBLEM, "sites": out}, indent=2) + "\n")
    np.savez_compressed(ROOT / "results" / "sensitivity_samples.npz", X=X, **samples)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 128)
