"""Track 2e: which limit binds a transformer's peak, insulation aging or temperature.

Prediction stated and pushed before this script existed: notes/predictions.md, session 8.

Sessions 5 to 7 size every transformer by insulation aging alone (p_star). This script adds
temperature limits, marched with the same Clause 7 model over the same years, and reports the
binding tolerable peak: the lowest of the aging peak and the limit peaks. Limit sets:
  a_distribution   top oil 120 deg C and hot spot 200 deg C: the residential distribution
                   transformer limits restated from C57.91-2011 by Dong, Nassif and Li (2019)
  b_hot_spot_140   hot spot 140 deg C, the long-time emergency level
  c_hot_spot_120   hot spot 120 deg C, a stricter cap
Applied to the measured building-years (session 6), the simulated home groups at 15 minutes
(session 5), and the shared-transformer groups (session 7, rebuilt with the same seed).

    python scripts/run_limits.py electricity_cleaned.csv bdg2_meta.csv bdg2_weather.csv

Needs results/building_aging.csv, results/building_groups.csv and results/feeder_aging_by_group.csv.
Outputs results/limits.json, results/limits_buildings.csv, results/limits_groups.csv,
results/limits_homes.csv.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import run_building_aging as rba  # noqa: E402
import run_building_groups as rbg  # noqa: E402

from ratinggap import building_aging as ba  # noqa: E402
from ratinggap import feeder_aging as fa  # noqa: E402

LIMITS = {"top_oil_120": {"top_oil_c": 120.0}, "hot_spot_200": {"hot_spot_c": 200.0},
          "hot_spot_140": {"hot_spot_c": 140.0}, "hot_spot_120": {"hot_spot_c": 120.0}}
SCENARIOS = {"a_distribution": ["top_oil_120", "hot_spot_200"], "b_hot_spot_140": ["hot_spot_140"],
             "c_hot_spot_120": ["hot_spot_120"]}


def limit_peaks(shape: np.ndarray, amb: np.ndarray, step: float) -> dict:
    return {name: ba.limit_peak(shape, amb, step, **kw) for name, kw in LIMITS.items()}


def bind(df: pd.DataFrame, aging_col: str = "p_star") -> pd.DataFrame:
    """Binding peak and binding limit for each scenario, added as columns."""
    for scen, lims in SCENARIOS.items():
        cols = [aging_col] + [f"p_{lim}" for lim in lims]
        vals = df[cols].to_numpy()
        df[f"p_bind_{scen}"] = vals.min(axis=1)
        names = np.array(["aging"] + lims)
        df[f"binder_{scen}"] = names[vals.argmin(axis=1)]
    return df


def ambient_share(d: pd.DataFrame, col: str) -> tuple[float, float]:
    """Session 6's split: Shapley share of explained log variance carried by air temperature."""
    y = np.log(d[col].to_numpy())

    def r2_of(cols):
        X = np.column_stack([np.ones(len(d))] + cols)
        b, *_ = np.linalg.lstsq(X, y, rcond=None)
        return 1 - float(((y - X @ b) ** 2).sum() / ((y - y.mean()) ** 2).sum())
    amb = [d.ambient_top10_c.to_numpy()]
    shp = [np.log(d.load_factor).to_numpy(), np.log(np.maximum(d.longest_run_80_h, 1.0)).to_numpy()]
    full, ra, rs = r2_of(amb + shp), r2_of(amb), r2_of(shp)
    return 0.5 * (ra + full - rs) / full, full


def loso(d: pd.DataFrame, col: str) -> dict:
    """Session 6's leave-one-site-out screen, refitted to the binding peak."""
    y = np.log(d[col])
    pred, const = pd.Series(np.nan, index=d.index), pd.Series(np.nan, index=d.index)
    for s in d.site.unique():
        tr, te = d[d.site != s], d[d.site == s]
        b, *_ = np.linalg.lstsq(rba.design(tr), np.log(tr[col]), rcond=None)
        pred[te.index] = np.exp(rba.design(te) @ b)
        const[te.index] = tr[col].median()
    err, err0 = (pred - d[col]).abs() / d[col], (const - d[col]).abs() / d[col]
    return {"r2_log": round(1 - float(((np.log(pred) - y) ** 2).sum() / ((y - y.mean()) ** 2).sum()), 3),
            "within_10pct": round(float((err <= 0.10).mean()), 3),
            "constant_within_10pct": round(float((err0 <= 0.10).mean()), 3)}


def summary(d: pd.DataFrame) -> dict:
    out = {}
    for scen in SCENARIOS:
        pb, bd = d[f"p_bind_{scen}"], d[f"binder_{scen}"]
        out[scen] = {"share_temperature_binds": round(float((bd != "aging").mean()), 4),
                     "binder_shares": {k: round(float(v), 4) for k, v in bd.value_counts(normalize=True).items()},
                     "p_bind_quantiles": {f"p{q}": round(float(pb.quantile(q / 100)), 3) for q in (5, 50, 95)},
                     "median_p_bind_over_p_star": round(float((pb / d.p_star).median()), 3),
                     "share_below_1_2": round(float((pb < 1.2).mean()), 4)}
    for lim in LIMITS:
        out[f"p_{lim}_median"] = round(float(d[f"p_{lim}"].median()), 3)
        out[f"p_{lim}_at_bounds"] = int(((d[f"p_{lim}"] < 0.31) | (d[f"p_{lim}"] > 4.99)).sum())
    return out


def homes() -> pd.DataFrame:
    z = pd.read_csv(ROOT / "results" / "feeder_aging_by_group.csv")
    shapes, ambs = [], []
    for r in z.itertuples():
        kva = fa.kva(fa.load_group(r.scenario, r.climate))
        shapes.append(kva / kva.max())
        ambs.append(fa.ambient_15min(r.climate))
    sh, am = np.column_stack(shapes), np.column_stack(ambs)
    h = z[["scenario", "climate", "p_star", "load_factor"]].copy()
    for name, p in limit_peaks(sh, am, 15.0).items():
        h[f"p_{name}"] = p
    return bind(h)


def main(elec_csv: str, meta_csv: str, weather_csv: str) -> None:
    single = pd.read_csv(ROOT / "results" / "building_aging.csv")
    grp = pd.read_csv(ROOT / "results" / "building_groups.csv", dtype={"k": str})
    grp = grp[grp.variant == "equal_peak"].set_index(["year", "site", "k", "draw"])
    _, e, w, _ = rba.load(elec_csv, meta_csv, weather_csv)
    rng = np.random.default_rng(rbg.SEED)  # the same draws as scripts/run_building_groups.py
    bframes, gframes = [], []
    for year in (2016, 2017):
        x, amb, site, idx, _, _ = rba.clean_year(e, w, year)
        sy = single[single.year == year].reset_index(drop=True)
        if list(sy.building_id) != list(x.columns):
            raise SystemExit("building set differs from results/building_aging.csv; rerun run_building_aging.py")
        load = x.to_numpy(float)
        shape = load / load.max(axis=0)
        lp = limit_peaks(shape, amb, 60.0)
        for name, p in lp.items():
            sy[f"p_{name}"] = p
        bframes.append(sy)
        rows, eq, _, am = rbg.build_groups(x, amb, site, sy.p_star.to_numpy(float), rng)
        glp = limit_peaks(eq / eq.max(axis=0), am, 60.0)
        g = pd.DataFrame({"year": year, "site": [r["site"] for r in rows], "k": [str(r["k"]) for r in rows],
                          "draw": [r["draw"] for r in rows], "n_members": [r["n_members"] for r in rows],
                          "cf_check": [r["eq_group_peak"] / r["n_members"] for r in rows]})
        g["p_star"] = grp.loc[list(zip(g.year, g.site, g.k, g.draw)), "p_star_group"].to_numpy()
        if not np.allclose(g.cf_check, grp.loc[list(zip(g.year, g.site, g.k, g.draw)), "cf"].to_numpy(), rtol=1e-5):
            raise SystemExit("rebuilt groups differ from results/building_groups.csv")
        for name, p in glp.items():
            g[f"p_{name}"] = p
        g = bind(g)
        sb = bind(sy.copy())
        for scen in SCENARIOS:
            mem = [sb[f"p_bind_{scen}"].to_numpy()[r["members"]] for r in rows]
            err = []
            for j, pm in enumerate(mem):
                _, hh, _ = ba.sharing_terms(np.ones((len(pm), 1)), pm[:, None], np.array([1.0]), np.array([1.0]))
                err.append(g[f"p_bind_{scen}"].iloc[j] / hh[0] - 1)
            g[f"coincidence_sizing_error_{scen}"] = err
        gframes.append(g.drop(columns="cf_check"))
        print(year, "buildings", len(sy), "groups", len(g), flush=True)
    d = bind(pd.concat(bframes, ignore_index=True))
    g = pd.concat(gframes, ignore_index=True)
    h = homes()

    keep = ["building_id", "year", "site", "use", "p_star"] + [f"p_{n}" for n in LIMITS] + \
        [c for s in SCENARIOS for c in (f"p_bind_{s}", f"binder_{s}")]
    d[keep].to_csv(ROOT / "results" / "limits_buildings.csv", index=False, float_format="%.5g")
    g.to_csv(ROOT / "results" / "limits_groups.csv", index=False, float_format="%.6g")
    h.to_csv(ROOT / "results" / "limits_homes.csv", index=False, float_format="%.5g")

    head = {"limits_c": {k: list(v.values())[0] for k, v in LIMITS.items()}, "scenarios": SCENARIOS,
            "n_building_years": int(len(d)), "p_star_median": round(float(d.p_star.median()), 3),
            "buildings": summary(d)}
    sa, full = ambient_share(d, "p_bind_a_distribution")
    sa_aging, _ = ambient_share(d, "p_star")
    head["ambient_share_of_explained_variance"] = {
        "aging_only": round(sa_aging, 3), "a_distribution": round(sa, 3),
        "b_hot_spot_140": round(ambient_share(d, "p_bind_b_hot_spot_140")[0], 3),
        "c_hot_spot_120": round(ambient_share(d, "p_bind_c_hot_spot_120")[0], 3)}
    head["r2_in_sample_log_a_distribution"] = round(full, 3)
    head["loso_screen"] = {"aging_only": loso(d, "p_star"), "a_distribution": loso(d, "p_bind_a_distribution")}
    # added after seeing the results, not predicted: where temperature binds, by load factor
    terc = pd.qcut(d.load_factor, 3, labels=["low", "mid", "high"])
    tb = d[d.binder_a_distribution != "aging"]
    head["post_hoc_a_distribution"] = {
        "note": "added after the prediction was scored",
        "share_temperature_binds_by_load_factor_third": {
            str(k): round(float(v), 3) for k, v in (d.binder_a_distribution != "aging").groupby(terc, observed=True).mean().items()},
        "p_star_median_by_load_factor_third": {str(k): round(float(v), 3) for k, v in d.p_star.groupby(terc, observed=True).median().items()},
        "median_p_bind_over_p_star_when_temperature_binds": round(float((tb.p_bind_a_distribution / tb.p_star).median()), 3),
        "p5_p_bind_over_p_star_when_temperature_binds": round(float((tb.p_bind_a_distribution / tb.p_star).quantile(0.05)), 3)}
    head["p_bind_a_median_by_site"] = {s: round(float(v), 3) for s, v in d.groupby("site").p_bind_a_distribution.median().items()}
    head["homes"] = {"n_groups": int(len(h)), **summary(h),
                     "p_star_range": [round(float(h.p_star.min()), 3), round(float(h.p_star.max()), 3)],
                     "p_bind_a_range": [round(float(h.p_bind_a_distribution.min()), 3),
                                        round(float(h.p_bind_a_distribution.max()), 3)]}
    gs = {}
    for scen in SCENARIOS:
        col = f"coincidence_sizing_error_{scen}"
        gs[scen] = {k: {"median_error": round(float(g[g.k == k][col].median()), 4),
                        "share_undersized": round(float((g[g.k == k][col] < 0).mean()), 4)}
                    for k in [str(k) for k in rbg.KS] + ["all"]}
    head["shared_groups"] = gs
    b = head["buildings"]
    head["prediction_scoring"] = {
        "1_a_temperature_binds_more_than_half": bool(b["a_distribution"]["share_temperature_binds"] > 0.5),
        "1_a_median_binding_peak_1_35_to_1_60": bool(1.35 <= b["a_distribution"]["p_bind_quantiles"]["p50"] <= 1.60),
        "1_b_temperature_binds_more_than_90pct": bool(b["b_hot_spot_140"]["share_temperature_binds"] > 0.9),
        "1_falsified_a_binds_in_fewer_than_half": bool(b["a_distribution"]["share_temperature_binds"] < 0.5),
        "2_ambient_share_above_aging_only": bool(sa > sa_aging),
        "2_ambient_share_below_half": bool(sa < 0.5),
        "3_k8_undersize_2_to_10pct": bool(-0.10 <= gs["a_distribution"]["8"]["median_error"] <= -0.02),
    }
    (ROOT / "results" / "limits.json").write_text(json.dumps(head, indent=2) + "\n")
    print(json.dumps(head, indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:4])
