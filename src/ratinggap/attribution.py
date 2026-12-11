"""Track 4: which assumption carries the error.

For every hour, move from the static assumption set to the measured weather one
input at a time, in every order, and average each input's effect on
ln(actual / rating) over all 4! orders. That is the exact Shapley decomposition
over four inputs (2^4 = 16 heat-balance evaluations per hour), so the four
shares always add up to the total log error of that hour.

Inputs: ambient temperature, wind speed, wind angle, solar heat gain.
"""
from __future__ import annotations

from itertools import combinations
from math import factorial

import numpy as np
import pandas as pd

from .heat_balance import DRAKE, Conductor, ampacity

FACTORS = ("ambient", "wind_speed", "wind_angle", "solar")


def _rating(cond, t_max, elev, base, actual, subset):
    v = {f: (actual[f] if f in subset else base[f]) for f in FACTORS}
    return ampacity(cond, t_max, v["ambient"], v["wind_speed"], v["wind_angle"], v["solar"], elev)


def shapley(cond: Conductor, t_max: float, elev: float, base: dict, actual: dict) -> pd.DataFrame:
    """Exact Shapley shares of ln(I_actual / I_base) for each row.

    ``base`` and ``actual`` map each factor to a scalar or an array.
    """
    n = len(FACTORS)
    cache = {}
    for r in range(n + 1):
        for s in combinations(FACTORS, r):
            with np.errstate(divide="ignore"):
                cache[frozenset(s)] = np.log(_rating(cond, t_max, elev, base, actual, set(s)))
    out = {}
    for f in FACTORS:
        others = [g for g in FACTORS if g != f]
        acc = 0.0
        for r in range(n):
            w = factorial(r) * factorial(n - r - 1) / factorial(n)
            for s in combinations(others, r):
                s = frozenset(s)
                acc = acc + w * (cache[s | {f}] - cache[s])
        out[f] = acc
    df = pd.DataFrame(out)
    df["total"] = cache[frozenset(FACTORS)] - cache[frozenset()]
    return df


def attribute_station(sr, cond: Conductor = DRAKE, method: str = "static") -> pd.DataFrame:
    """Shapley shares of the log error of ``method`` against actual, per row of sr.frame."""
    fr = sr.frame
    a = sr.assumptions
    elev = 0.0  # elevation enters both sides equally; kept at the frame's convention below
    from .weather import load_station  # local import to avoid a cycle at module import

    elev = load_station(sr.station).attrs["station"].altitude_m
    qs_static = sr.design_ambient["static_qs_w_m"]
    if method == "static":
        amb = sr.design_ambient["annual"]
        base = {"ambient": amb, "wind_speed": a.wind_ms, "wind_angle": a.wind_angle_deg,
                "solar": qs_static}
    elif method == "aar":
        day = None
        # AAR uses the actual ambient, so only wind and sun can carry its error.
        from .weather import load_station as _ls

        wx = _ls(sr.station)
        day = np.tile(wx["zenith_deg"].to_numpy() < 90.0, len(fr) // len(wx))
        base = {"ambient": fr["t_air_c"].to_numpy(), "wind_speed": a.wind_ms,
                "wind_angle": a.wind_angle_deg, "solar": np.where(day, qs_static, 0.0)}
    else:
        raise ValueError(method)
    actual = {"ambient": fr["t_air_c"].to_numpy(), "wind_speed": fr["wind_ms"].to_numpy(),
              "wind_angle": fr["wind_angle"].to_numpy(), "solar": fr["q_s"].to_numpy()}
    sh = shapley(cond, a.t_max_c, elev, base, actual)
    sh["nonconservative"] = (fr[method] > fr["actual"]).to_numpy()
    return sh


def summarize(sh: pd.DataFrame) -> dict:
    """Two views: who moves the rating overall, and who causes the bad hours.

    * ``share_of_variation``: mean |share| of each factor over all hours, normalized.
    * ``share_of_shortfall``: over non-conservative hours only, each factor's
      negative contribution as a fraction of all negative contributions.
    """
    finite = np.isfinite(sh[list(FACTORS)]).all(axis=1)
    dropped = int((~finite).sum())
    sh = sh[finite]
    absmean = {f: float(np.abs(sh[f]).mean()) for f in FACTORS}
    tot = sum(absmean.values())
    out = {"share_of_variation": {f: absmean[f] / tot for f in FACTORS}}
    bad = sh[sh["nonconservative"]]
    out["n_shortfall_rows"] = int(len(bad))
    if len(bad):
        neg = {f: float(np.clip(bad[f], None, 0).sum()) for f in FACTORS}
        tneg = sum(neg.values())
        out["share_of_shortfall"] = {f: (neg[f] / tneg if tneg else 0.0) for f in FACTORS}
    else:
        out["share_of_shortfall"] = {f: 0.0 for f in FACTORS}
    out["mean_log_gain"] = {f: float(sh[f].mean()) for f in FACTORS}
    # Hours where some partial assumption set leaves no thermal headroom at all
    # (rating of zero, log undefined) are dropped and counted, never imputed.
    out["rows_dropped_nonfinite"] = dropped
    return out
