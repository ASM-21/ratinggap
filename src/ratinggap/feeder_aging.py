"""Track 2b: transformer aging under simulated home loads (OCHRE), per unit of peak.

A percent-of-nameplate peak screen treats every 120% peak alike. Here a transformer is sized so
that its annual 15-minute kVA peak is p times nameplate, then marched through the year with the
Clause 7 model (src/ratinggap/transformer.py) under that climate's own TMY3 air temperature.
The quantity of interest is p_star: the peak loading at which annual insulation aging equals
normal life (mean aging acceleration factor 1.0). If percent-of-peak screens were sound, p_star
would not depend on climate or on what the homes heat and cool with.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from . import transformer as tx
from . import weather

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "ochre" / "feeder_loads.npz"
STEP_MIN = 15.0
STEPS_PER_HOUR = 4
SEASONS = {"winter": (12, 1, 2), "summer": (6, 7, 8), "shoulder": (3, 4, 5, 9, 10, 11)}
_MONTH = None


def months() -> np.ndarray:
    """Month of each 15-minute step of 2018 (a 365-day year starting Monday 1 January)."""
    global _MONTH
    if _MONTH is None:
        days = np.cumsum([0, 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])
        day = np.arange(365 * 96) // 96
        _MONTH = np.searchsorted(days, day, side="right")
    return _MONTH


def load_group(scenario: str, climate: str, path: Path = DATA) -> dict[str, np.ndarray]:
    z = np.load(path)
    return {k.split("|")[2]: z[k].astype(float) for k in z.files if k.startswith(f"{scenario}|{climate}|")}


def kva(group: dict[str, np.ndarray]) -> np.ndarray:
    return np.hypot(group["total_kw"], group["total_kvar"])


def ambient_15min(site_id: str) -> np.ndarray:
    """TMY3 dry bulb interpolated to quarter hours. EPW row h covers local hour [h-1, h)."""
    site = {s.site_id: s for s in weather.load_manifest(which=None)}[site_id]
    _, df = weather.load_site(site)
    t = df.ambient_c.to_numpy(float)
    mid = np.arange(8760) + 0.5
    q = (np.arange(8760 * STEPS_PER_HOUR) + 0.5) / STEPS_PER_HOUR
    return np.interp(q, mid, t)


def aging(load_kva: np.ndarray, ambient_c: np.ndarray, peak_pu: float, spec: tx.TransformerSpec = tx.DISTRIBUTION_65C) -> dict:
    """Size the transformer so the annual peak is peak_pu of nameplate; return aging by season."""
    rating = load_kva.max() / peak_pu
    res = tx.simulate(spec, load_kva / rating, ambient_c, STEP_MIN)
    faa = res.faa.to_numpy()
    m = months()
    total = faa.sum()
    return {"annual_equivalent_aging": float(faa.mean()),
            "max_hot_spot_c": float(res.hot_spot_c.max()),
            **{f"share_{s}": float(faa[np.isin(m, ms)].sum() / total) for s, ms in SEASONS.items()}}


def equal_life_peak(load_kva: np.ndarray, ambient_c: np.ndarray, spec: tx.TransformerSpec = tx.DISTRIBUTION_65C,
                    target: float = 1.0) -> float:
    """Peak loading (per unit of nameplate) at which annual mean aging equals target."""
    lo, hi = 0.3, 4.0
    for _ in range(50):
        mid = 0.5 * (lo + hi)
        if aging(load_kva, ambient_c, mid, spec)["annual_equivalent_aging"] < target:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def peak_month(load_kva: np.ndarray) -> int:
    return int(months()[int(np.argmax(load_kva))])


def load_factor(load_kva: np.ndarray) -> float:
    return float(load_kva.mean() / load_kva.max())


def peak_duration_hours(load_kva: np.ndarray, frac: float = 0.8) -> float:
    """Longest run of consecutive steps at or above frac of the annual peak, in hours."""
    above = load_kva >= frac * load_kva.max()
    best = run = 0
    for a in above:
        run = run + 1 if a else 0
        best = max(best, run)
    return best * STEP_MIN / 60.0
