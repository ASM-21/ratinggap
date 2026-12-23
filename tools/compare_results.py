"""Compare regenerated results with the committed ones, allowing for floating-point noise.

CI reruns the analysis and then runs this. It compares every tracked file under results/, the
figure data tables (figures/*_data.csv) and the vendored samples (data/bdg2_meters/*.npz)
against their committed versions (git HEAD): numbers must agree within a relative tolerance,
everything else exactly. Gzipped files are compared by their decompressed content (a gzipped CSV
as a CSV), since the same data compresses to different bytes under different zlib builds. Figures themselves are not compared, since fonts and library versions
change their pixels without changing what they show. Exits 1 and lists the differences if any
file drifted, or if the rerun wrote a results file that is not committed.

    python tools/compare_results.py [--rel 2e-4]
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def committed(path: str) -> bytes:
    return subprocess.check_output(["git", "show", f"HEAD:{path}"], cwd=ROOT)


def tracked(pattern: str) -> list[str]:
    return subprocess.check_output(["git", "ls-files", pattern], cwd=ROOT, text=True).split()


def close(a, b, rel: float) -> bool:
    return math.isclose(a, b, rel_tol=rel, abs_tol=1e-9) or (math.isnan(a) and math.isnan(b))


def diff_json(a, b, rel: float, where: str = "") -> list[str]:
    if isinstance(a, dict) and isinstance(b, dict):
        out = [f"{where}/{k}: only in one version" for k in sorted(set(a) ^ set(b))]
        for k in sorted(set(a) & set(b)):
            out += diff_json(a[k], b[k], rel, f"{where}/{k}")
        return out
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{where}: length {len(a)} vs {len(b)}"]
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in diff_json(x, y, rel, f"{where}[{i}]")]
    num = (int, float)
    if isinstance(a, num) and isinstance(b, num) and not isinstance(a, bool) and not isinstance(b, bool):
        return [] if close(float(a), float(b), rel) else [f"{where}: {a} vs {b}"]
    return [] if a == b else [f"{where}: {a!r} vs {b!r}"]


def diff_csv(old: bytes, new: bytes, rel: float) -> list[str]:
    a, b = pd.read_csv(io.BytesIO(old)), pd.read_csv(io.BytesIO(new))
    if list(a.columns) != list(b.columns) or len(a) != len(b):
        return [f"shape or columns changed: {a.shape} vs {b.shape}"]
    out = []
    for c in a.columns:
        x, y = a[c], b[c]
        if pd.api.types.is_numeric_dtype(x) and pd.api.types.is_numeric_dtype(y):
            ok = np.isclose(x.to_numpy(float), y.to_numpy(float), rtol=rel, atol=1e-9, equal_nan=True)
        else:
            ok = ((x == y) | (x.isna() & y.isna())).to_numpy(bool)  # missing text never equals itself
        if not ok.all():
            i = int(np.flatnonzero(~ok)[0])
            out.append(f"{c}: {int((~ok).sum())} rows differ, first row {i}: {x.iloc[i]} vs {y.iloc[i]}")
    return out


def diff_npz(old: bytes, new: bytes, rel: float) -> list[str]:
    a, b = np.load(io.BytesIO(old)), np.load(io.BytesIO(new))
    if sorted(a.files) != sorted(b.files):
        return ["array names changed"]
    out = []
    for k in a.files:
        x, y = a[k], b[k]
        if x.shape != y.shape:
            out.append(f"{k}: shape {x.shape} vs {y.shape}")
        elif x.dtype.kind in "fc" and not np.allclose(x, y, rtol=rel, atol=1e-6, equal_nan=True):
            out.append(f"{k}: values differ")
        elif x.dtype.kind not in "fc" and not np.array_equal(x, y):
            out.append(f"{k}: values differ")
    return out


def diff_file(name: str, old: bytes, new: bytes, rel: float) -> list[str]:
    """Differences between the committed (old) and regenerated (new) bytes of one file."""
    if name.endswith(".gz"):
        try:
            old, new = gzip.decompress(old), gzip.decompress(new)
        except (OSError, EOFError) as e:
            return [f"not valid gzip: {e}"]
        name = name[:-3]
    if name.endswith(".json"):
        return diff_json(json.loads(old), json.loads(new), rel)
    if name.endswith(".csv"):
        return diff_csv(old, new, rel)
    if name.endswith(".npz"):
        return diff_npz(old, new, rel)
    return [] if old == new else ["bytes differ"]


def main(rel: float) -> int:
    files = tracked("results/") + tracked("figures/*_data.csv") + tracked("data/bdg2_meters/*.npz")
    problems = {}
    for f in files:
        new = ROOT / f
        if not new.exists():
            problems[f] = ["missing after the rerun"]
            continue
        d = diff_file(f, committed(f), new.read_bytes(), rel)
        if d:
            problems[f] = d
    extra = set(subprocess.check_output(["git", "ls-files", "--others", "--exclude-standard", "results/"],
                                        cwd=ROOT, text=True).split())
    for f in sorted(extra):
        problems[f] = ["written by the rerun but not committed"]
    for f, d in problems.items():
        print(f"{f}:")
        for line in d[:10]:
            print("   ", line)
    print(f"compared {len(files)} files: {'OK' if not problems else f'{len(problems)} drifted'}")
    return 1 if problems else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--rel", type=float, default=2e-4)
    sys.exit(main(ap.parse_args().rel))
