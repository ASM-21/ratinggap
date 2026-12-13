"""Track 2d: measured buildings sharing one transformer.

Prediction stated and pushed before this script existed: notes/predictions.md, session 7.

Same input and quality rules as scripts/run_building_aging.py (which must be run first: it
supplies each building-year's own p_star):

    python scripts/run_building_groups.py electricity_cleaned.csv bdg2_meta.csv bdg2_weather.csv

Groups of k buildings from one site and year, k = 2, 4, 8, 16, 32 (only where the site-year has
at least 2k buildings), 25 random groups each, plus one group of every building at the site.
Two ways to sum:
  equal_peak  each building's load is first divided by its own annual peak, so every member
              counts equally, as similar-sized customers on one transformer would (main case)
  raw_kw      loads summed as metered, so large buildings dominate (variant)
For each group: the summed load's p_star (same Clause 7 march and bisection as single
buildings), the coincidence factor CF, the peak-weighted harmonic mean H of the members' own
p_star, and the shared nameplate over the sum of separate nameplates, which equals
CF x H / p_star_group exactly. Sizing by coincidence alone assumes H / p_star_group = 1; its
error is p_star_group / H - 1.

Outside checks: the session 6 screen, fitted on single buildings only, applied to the groups;
a cluster bootstrap over sites; the k = 8 result site by site.

Outputs results/building_groups.csv, results/building_groups.json and data/bdg2_meters/groups_sample.npz
(eight groups' summed loads, so tests can recompute their p_star without the 175 MB file)
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import run_building_aging as rba  # noqa: E402

from ratinggap import building_aging as ba  # noqa: E402
from ratinggap import screen  # noqa: E402

KS = (2, 4, 8, 16, 32)
DRAWS = 25
SEED = 20261213
BOOT = 2000


def build_groups(x: pd.DataFrame, amb: np.ndarray, site: np.ndarray, p_ind: np.ndarray, rng) -> tuple:
    """Member lists for every group in one year, with the summed loads for both variants."""
    load = x.to_numpy(float)
    peak = load.max(axis=0)
    shape = load / peak
    rows, eq_cols, raw_cols, amb_cols = [], [], [], []
    for s in sorted(set(site)):
        cols = np.flatnonzero(site == s)
        n = len(cols)
        plan = [(k, d, rng.choice(cols, k, replace=False)) for k in KS if 2 * k <= n for d in range(DRAWS)]
        plan.append(("all", 0, cols))
        for k, d, m in plan:
            eq, raw = shape[:, m].sum(axis=1), load[:, m].sum(axis=1)
            eq_cols.append(eq)
            raw_cols.append(raw)
            amb_cols.append(amb[:, m[0]])
            rows.append({"site": s, "k": k, "n_members": len(m), "draw": d, "members": m,
                         "eq_peaks": np.ones(len(m)), "raw_peaks": peak[m], "p_ind": p_ind[m],
                         "eq_group_peak": eq.max(), "raw_group_peak": raw.max()})
    return rows, np.column_stack(eq_cols), np.column_stack(raw_cols), np.column_stack(amb_cols)


def score(rows: list, summed: np.ndarray, amb: np.ndarray, idx: pd.DatetimeIndex, variant: str, beta) -> pd.DataFrame:
    shp = summed / summed.max(axis=0)
    p_group = ba.equal_life_peak(shp, amb, 60.0)
    f = rba.features(shp, amb, idx)
    out = []
    for j, r in enumerate(rows):
        pk = r[f"{variant}_peaks"][:, None]
        cf, h, sav = ba.sharing_terms(pk, r["p_ind"][:, None], np.array([r[f"{variant}_group_peak"]]),
                                      np.array([p_group[j]]))
        out.append({"variant": variant, "site": r["site"], "k": str(r["k"]), "n_members": r["n_members"],
                    "draw": r["draw"], "cf": cf[0], "h": h[0], "p_star_group": p_group[j], "saving": sav[0],
                    "headroom_ratio": h[0] / p_group[j], "coincidence_sizing_error": p_group[j] / h[0] - 1})
    out = pd.concat([pd.DataFrame(out), f[["load_factor", "ambient_top10_c", "longest_run_80_h"]]], axis=1)
    out["screen"] = np.exp(rba.design(out) @ beta)
    return out


def q(s: pd.Series) -> dict:
    return {"p25": round(float(s.quantile(0.25)), 4), "median": round(float(s.median()), 4),
            "p75": round(float(s.quantile(0.75)), 4)}


def cluster_boot(g: pd.DataFrame, col: str, rng) -> list:
    sites = g.site.unique()
    by = {s: g.loc[g.site == s, col].to_numpy() for s in sites}
    meds = [np.median(np.concatenate([by[s] for s in rng.choice(sites, len(sites))])) for _ in range(BOOT)]
    return [round(float(np.percentile(meds, 2.5)), 4), round(float(np.percentile(meds, 97.5)), 4)]


def main(elec_csv: str, meta_csv: str, weather_csv: str) -> None:
    single = pd.read_csv(ROOT / "results" / "building_aging.csv")
    beta = rba.fit(single)
    _, e, w, _ = rba.load(elec_csv, meta_csv, weather_csv)
    rng = np.random.default_rng(SEED)
    frames, kept = [], {}
    pick = np.random.default_rng(SEED + 2)  # its own stream, so choosing the sample cannot move the groups
    for year in (2016, 2017):
        x, amb, site, idx, _, _ = rba.clean_year(e, w, year)
        sy = single[single.year == year].set_index("building_id")
        if list(sy.index) != list(x.columns):
            raise SystemExit("building set differs from results/building_aging.csv; rerun run_building_aging.py")
        rows, eq, raw, am = build_groups(x, amb, site, sy.p_star.to_numpy(float), rng)
        for variant, summed in (("eq", eq), ("raw", raw)):
            d = score(rows, summed, am, idx, variant, beta)
            d.insert(0, "year", year)
            frames.append(d)
            if variant == "eq":
                for k in ("2", "8", "32", "all"):
                    j = int(pick.choice(np.flatnonzero(d.k.to_numpy() == k)))
                    tag = f"{year}_{d.site[j]}_{k}_{d.draw[j]}"
                    kept[f"{tag}|shape"] = (summed[:, j] / summed[:, j].max()).astype(np.float32)
                    kept[f"{tag}|ambient"] = am[:, j].astype(np.float32)
                    kept[f"{tag}|p_star_group"] = np.array(d.p_star_group[j])
        print(year, len(rows), "groups", flush=True)
    out = ROOT / "data" / "bdg2_meters"
    np.savez_compressed(out / "groups_sample.npz", **kept)
    (out / "groups_sample.txt").write_text(
        "groups_sample.npz: the summed, peak-scaled hourly load of eight building groups (one each of 2, 8 and 32 buildings "
        "and a whole site, per year; keys are year_site_k_draw), with site air temperature and the group p_star, written by "
        "scripts/run_building_groups.py so tests can recompute p_star. A derivative of Building Data Genome 2; it stays "
        "under CC BY-SA 4.0.\n"
        f"sha256 {hashlib.sha256((out / 'groups_sample.npz').read_bytes()).hexdigest()}\n")
    d = pd.concat(frames, ignore_index=True)
    d["variant"] = d.variant.map({"eq": "equal_peak", "raw": "raw_kw"})
    d.to_csv(ROOT / "results" / "building_groups.csv", index=False, float_format="%.6g")

    boot_rng = np.random.default_rng(SEED + 1)
    head = {"n_groups": int(len(d) // 2), "draws_per_k": DRAWS, "ks": list(KS),
            "single_building_p_star_median": round(float(single.p_star.median()), 4),
            "single_building_load_factor_median": round(float(single.load_factor.median()), 4)}
    for variant, g in d.groupby("variant"):
        by_k = {}
        for k in [str(k) for k in KS] + ["all"]:
            gk = g[g.k == k]
            by_k[k] = {"n_groups": int(len(gk)), "n_sites": int(gk.site.nunique()),
                       "cf": q(gk.cf), "headroom_ratio": q(gk.headroom_ratio), "saving": q(gk.saving),
                       "p_star_group": q(gk.p_star_group), "load_factor": q(gk.load_factor),
                       "coincidence_sizing_error": q(gk.coincidence_sizing_error),
                       "share_undersized": round(float((gk.coincidence_sizing_error < 0).mean()), 4)}
        head[variant] = by_k
    g = d[d.variant == "equal_peak"]
    g8 = g[g.k == "8"]
    site8 = g8.groupby("site").headroom_ratio.median()
    meds = [head["equal_peak"][str(k)]["headroom_ratio"]["median"] for k in KS]
    rise = np.diff(meds)
    head["giveback_share_of_coincidence_saving"] = {
        k: round(float(((g[g.k == k].saving - g[g.k == k].cf) / (1 - g[g.k == k].cf)).median()), 4)
        for k in [str(k) for k in KS] + ["all"]}
    # the same trend on a fixed set of site-years (those large enough for k = 32), so a change in site mix cannot make it
    big = g[g.k == str(KS[-1])][["year", "site"]].drop_duplicates()
    gf = g.merge(big, on=["year", "site"])
    head["fixed_site_years_for_trend"] = [f"{s} {y}" for y, s in big.itertuples(index=False)]
    head["headroom_ratio_median_by_k_fixed_site_years"] = {
        str(k): round(float(gf[gf.k == str(k)].headroom_ratio.median()), 4) for k in KS}
    head["k8_site_medians_headroom_ratio"] = {s: round(float(v), 4) for s, v in site8.items()}
    head["k8_sites_with_headroom_ratio_above_1"] = [int((site8 > 1).sum()), int(len(site8))]
    head["k8_bootstrap_95ci"] = {"headroom_ratio": cluster_boot(g8, "headroom_ratio", boot_rng),
                                 "coincidence_sizing_error": cluster_boot(g8, "coincidence_sizing_error", boot_rng)}
    sg = g[g.k != "all"]
    head["screen_on_groups"] = {"spearman": round(screen.spearman(sg.screen, sg.p_star_group), 3),
                                "median_ratio_screen_over_actual": round(float((sg.screen / sg.p_star_group).median()), 3),
                                "within_10pct": round(float(((sg.screen - sg.p_star_group).abs() / sg.p_star_group <= 0.10).mean()), 3),
                                "spearman_within_k8": round(screen.spearman(g8.screen, g8.p_star_group), 3)}
    k8_err = head["equal_peak"]["8"]["coincidence_sizing_error"]["median"]
    k8_h = head["equal_peak"]["8"]["headroom_ratio"]["median"]
    sc = head["screen_on_groups"]
    head["prediction_scoring"] = {
        "1_headroom_ratio_above_1_every_k": bool(all(m > 1 for m in meds)),
        "1_rises_with_k": bool((rise > 0).all()),
        "1_levels_off": bool(rise[-1] < rise[0]),
        "1_k8_undersize_between_2_and_10_pct": bool(-0.10 <= k8_err <= -0.02),
        "2_falsified_k8_headroom_ratio_below_1_02": bool(k8_h < 1.02),
        "3_screen_spearman_at_least_0_7": bool(sc["spearman"] >= 0.7),
        "3_screen_median_ratio_0_9_to_1_1": bool(0.9 <= sc["median_ratio_screen_over_actual"] <= 1.1),
    }
    (ROOT / "results" / "building_groups.json").write_text(json.dumps(head, indent=2) + "\n")
    print(json.dumps(head, indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:4])
