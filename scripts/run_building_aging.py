"""Track 2c: transformer aging under measured building loads.

Input (not vendored; 175 MB): Building Data Genome 2 hourly electricity, cleaned,
  https://media.githubusercontent.com/media/buds-lab/building-data-genome-project-2/
  9b97ccbe90096aff42ed4fd6493bf7ae692d7118/data/meters/cleaned/electricity_cleaned.csv
  (CC BY-SA 4.0; SHA-256 checked below), with BDG2's metadata and weather files.

    python scripts/run_building_aging.py electricity_cleaned.csv bdg2_meta.csv bdg2_weather.csv

Sites: BDG2 sites with coordinates, minus those in grid regions this repo excludes (the same
rule as data/bdg2). Each calendar year of each meter is a building-year. Quality rules:
  coverage    at least 95% of hours present, at most 2% zero hours
  gaps        linear fill up to 3 hours, longer gaps take that building-year's median for the
              same hour of the week
  spikes      set aside if the annual peak exceeds 2.5 times the 99.5th percentile (a meter glitch or a
              genuinely short peak; the two cannot be told apart), and their p_star reported separately
  weather     site air temperature, linear fill up to 6 hours; building-years with more than
              1% of hours still missing are dropped
Per building-year: p_star (annual hourly peak, x nameplate, at which a dedicated transformer
ages at the normal rate), load factor, mean air temperature in the top 10% of load hours, the
longest run at or above 80% of peak, and peak month.

Tests of the result:
  1. How much of p_star varies between sites (climate) vs within a site (building)?
  2. A three-feature screen fitted with each site left out in turn, against a constant.
  3. The same screen, fitted on all buildings, applied to the 18 OCHRE home groups (hourly):
     commercial-to-residential transfer, out of domain.
  4. How far hourly data overstates p_star, measured on the OCHRE groups (15-minute vs hourly).

Outputs results/building_aging.csv, results/building_aging.json, data/bdg2_meters/sample.npz
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from ratinggap import building_aging as ba
from ratinggap import feeder_aging as fa
from ratinggap import screen

ROOT = Path(__file__).resolve().parents[1]
ELEC_SHA256 = "b6ffc9b4dfcefe5c753594730a08ae822b0d50fec6815abb8f185591e6c630a3"
WEATHER_SHA256 = "a8189f1c6acdf3b9933a9e6354b8e7c1278cd56a7075929623a17565d44f04bd"
META_SHA256 = "992d0b29f24f96ad4332bc4dbb534b7bdd7dd2689aad093f94e93068ecddca02"
EXCLUDED_SITES = ("Rat", "Peacock")  # grid regions this repo excludes; sites without coordinates also dropped
MIN_COVERAGE, MAX_ZERO, SPIKE = 0.95, 0.02, 2.5
SAMPLE_N = 24
SEED = 20261212


def sha(path: str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(elec_csv: str, meta_csv: str, weather_csv: str):
    for p_, s_ in ((elec_csv, ELEC_SHA256), (weather_csv, WEATHER_SHA256), (meta_csv, META_SHA256)):
        if sha(p_) != s_:
            raise SystemExit(f"{p_}: hash does not match the pinned file")
    meta = pd.read_csv(meta_csv)
    sites = meta.dropna(subset=["lat", "lng"]).site_id.unique()
    sites = sorted(s for s in sites if s not in EXCLUDED_SITES)
    e = pd.read_csv(elec_csv, parse_dates=["timestamp"]).set_index("timestamp")
    e = e[[c for c in e.columns if c.split("_")[0] in sites]]
    w = pd.read_csv(weather_csv, parse_dates=["timestamp"])
    w = w[w.site_id.isin(sites)].pivot_table(index="timestamp", columns="site_id", values="airTemperature")
    return meta.set_index("building_id"), e, w, sites


def clean_year(e: pd.DataFrame, w: pd.DataFrame, year: int):
    idx = pd.date_range(f"{year}-01-01", f"{year}-12-31 23:00", freq="h")
    x = e.reindex(idx)
    cov, zero = x.notna().mean(), (x == 0).mean()
    ok = (cov >= MIN_COVERAGE) & (zero <= MAX_ZERO)
    x = x.loc[:, ok]
    x = x.interpolate(limit=3, limit_area="inside")
    how = idx.dayofweek * 24 + idx.hour
    med = x.groupby(how).transform("median")
    x = x.fillna(med).bfill().ffill()
    peak, p995 = x.max(), x.quantile(0.995)
    spike = peak > SPIKE * p995
    spiky = x.loc[:, spike & (peak > 0)]
    x = x.loc[:, ~spike & (peak > 0)]
    wy = w.reindex(idx).interpolate(limit=6, limit_area="inside")
    site = np.array([c.split("_")[0] for c in x.columns])
    wmiss = wy.isna().mean()
    good_site = set(wmiss[wmiss <= 0.01].index)
    keep = np.array([s in good_site for s in site])
    x = x.loc[:, keep]
    site = site[keep]
    wy = wy.interpolate(limit_direction="both")
    amb = np.column_stack([wy[s].to_numpy() for s in site])
    counts = {"meters_in": int(e.shape[1]), "coverage_or_zero_fail": int((~ok).sum()), "spike_fail": int(spike.sum()),
              "weather_fail": int((~keep).sum()), "kept": int(x.shape[1])}
    s_site = np.array([c.split("_")[0] for c in spiky.columns])
    s_keep = np.array([s in good_site for s in s_site])
    spiky = spiky.loc[:, s_keep]
    s_amb = np.column_stack([wy[s].to_numpy() for s in s_site[s_keep]]) if s_keep.any() else np.zeros((len(idx), 0))
    return x, amb, site, idx, counts, (spiky, s_amb)


def features(shape: np.ndarray, amb: np.ndarray, idx: pd.DatetimeIndex) -> pd.DataFrame:
    top = shape >= np.quantile(shape, 0.9, axis=0)
    return pd.DataFrame({
        "load_factor": shape.mean(axis=0),
        "ambient_top10_c": (amb * top).sum(axis=0) / top.sum(axis=0),
        "longest_run_80_h": ba.longest_run_hours(shape, 0.8, 60.0),
        "peak_month": idx.month.to_numpy()[shape.argmax(axis=0)],
        "ambient_at_peak_c": amb[shape.argmax(axis=0), np.arange(shape.shape[1])],
    })


def design(df: pd.DataFrame) -> np.ndarray:
    return np.column_stack([np.ones(len(df)), np.log(df.load_factor), df.ambient_top10_c,
                            np.log(np.maximum(df.longest_run_80_h, 1.0))])


def fit(df: pd.DataFrame) -> np.ndarray:
    beta, *_ = np.linalg.lstsq(design(df), np.log(df.p_star), rcond=None)
    return beta


def ochre_groups():
    """The 18 simulated-home groups at 15 minutes and averaged to hours."""
    z = pd.read_csv(ROOT / "results" / "feeder_aging_by_group.csv")
    rows, shapes_h, ambs_h = [], [], []
    for r in z.itertuples():
        kva = fa.kva(fa.load_group(r.scenario, r.climate))
        a15 = fa.ambient_15min(r.climate)
        kh, ah = ba.to_hourly(kva, 4), ba.to_hourly(a15, 4)
        shapes_h.append(kh / kh.max()); ambs_h.append(ah)
        rows.append({"scenario": r.scenario, "climate": r.climate, "p_star_15min": r.p_star,
                     "peak_hourly_over_15min": float(kh.max() / kva.max())})
    sh, am = np.column_stack(shapes_h), np.column_stack(ambs_h)
    out = pd.DataFrame(rows)
    out["p_star_hourly"] = ba.equal_life_peak(sh, am, 60.0)
    out["needed_ratio"] = out.peak_hourly_over_15min * out.p_star_15min / out.p_star_hourly  # hourly / 15-minute nameplate
    idx = pd.date_range("2018-01-01", periods=sh.shape[0], freq="h")
    return pd.concat([out, features(sh, am, idx)], axis=1)


def main(elec_csv: str, meta_csv: str, weather_csv: str) -> None:
    meta, e, w, sites = load(elec_csv, meta_csv, weather_csv)
    frames, counts, samples, spiky_p = [], {}, [], []
    rng = np.random.default_rng(SEED)
    for year in (2016, 2017):
        x, amb, site, idx, c, (spiky, s_amb) = clean_year(e, w, year)
        if spiky.shape[1]:
            s_load = spiky.to_numpy(float)
            spiky_p.append(ba.equal_life_peak(s_load / s_load.max(axis=0), s_amb, 60.0))
        counts[year] = c
        load_ = x.to_numpy(float)
        shape = load_ / load_.max(axis=0)
        p = ba.equal_life_peak(shape, amb, 60.0)
        f = features(shape, amb, idx)
        f.insert(0, "p_star", p)
        f.insert(0, "year", year)
        f.insert(0, "site", site)
        f.insert(0, "building_id", x.columns)
        f["use"] = meta.loc[x.columns, "primaryspaceusage"].fillna("unknown").to_numpy()
        f["peak_kw"] = load_.max(axis=0)
        frames.append(f)
        pick = rng.choice(shape.shape[1], SAMPLE_N // 2, replace=False)
        samples.append((year, x.columns[pick], shape[:, pick], amb[:, pick], p[pick]))
        print(year, c, flush=True)
    d = pd.concat(frames, ignore_index=True)
    d.to_csv(ROOT / "results" / "building_aging.csv", index=False, float_format="%.5g")

    # 1. between-site vs within-site variance of log p_star
    lp = np.log(d.p_star)
    site_mean = lp.groupby(d.site).transform("mean")
    between = float(((site_mean - lp.mean()) ** 2).sum() / ((lp - lp.mean()) ** 2).sum())
    use_mean = lp.groupby(d.use).transform("mean")
    by_use_share = float(((use_mean - lp.mean()) ** 2).sum() / ((lp - lp.mean()) ** 2).sum())
    # 2. leave-one-site-out screen
    pred = pd.Series(np.nan, index=d.index)
    const = pd.Series(np.nan, index=d.index)
    for s in d.site.unique():
        tr, te = d[d.site != s], d[d.site == s]
        pred[te.index] = np.exp(design(te) @ fit(tr))
        const[te.index] = tr.p_star.median()
    err, err0 = (pred - d.p_star).abs(), (const - d.p_star).abs()
    r2 = 1 - float(((np.log(pred) - lp) ** 2).sum() / ((lp - lp.mean()) ** 2).sum())
    # cross-track re-test: share of explained log p* variance carried by air temperature vs load shape
    def r2_of(cols):
        X = np.column_stack([np.ones(len(d))] + cols)
        b, *_ = np.linalg.lstsq(X, lp, rcond=None)
        return 1 - float(((lp - X @ b) ** 2).sum() / ((lp - lp.mean()) ** 2).sum())
    amb_col = [d.ambient_top10_c.to_numpy()]
    shape_cols = [np.log(d.load_factor).to_numpy(), np.log(np.maximum(d.longest_run_80_h, 1.0)).to_numpy()]
    full, ra, rs = r2_of(amb_col + shape_cols), r2_of(amb_col), r2_of(shape_cols)
    amb_shap = 0.5 * (ra + full - rs)
    # 3. transfer to simulated homes, 4. hourly bias
    beta = fit(d)
    og = ochre_groups()
    og["screen"] = np.exp(design(og) @ beta)
    q = d.p_star.quantile([0.05, 0.25, 0.5, 0.75, 0.95])
    uses = d.use.value_counts()
    head = {
        "sites": sites, "excluded_sites": list(EXCLUDED_SITES), "counts": {str(k): v for k, v in counts.items()},
        "n_building_years": int(len(d)), "n_buildings": int(d.building_id.nunique()), "n_sites": int(d.site.nunique()),
        "p_star_quantiles": {f"p{int(100 * k)}": round(float(v), 3) for k, v in q.items()},
        "share_below_1_2": round(float((d.p_star < 1.2).mean()), 3),
        "share_below_1_0": round(float((d.p_star < 1.0).mean()), 3),
        "load_factor_quantiles": [round(float(d.load_factor.quantile(0.05)), 3), round(float(d.load_factor.median()), 3),
                                  round(float(d.load_factor.quantile(0.95)), 3)],
        "between_site_share_of_log_variance": round(between, 3),
        "use_type_share_of_log_variance": round(by_use_share, 3),
        "p_star_median_by_use": {u: round(float(d[d.use == u].p_star.median()), 3) for u in uses[uses >= 30].index},
        "p_star_median_by_site": {s: round(float(g.p_star.median()), 3) for s, g in d.groupby("site")},
        "spearman_p_star_vs_load_factor": round(screen.spearman(d.p_star, d.load_factor), 3),
        "screen_coefficients": {"intercept": round(float(beta[0]), 4), "log_load_factor": round(float(beta[1]), 4),
                                "ambient_top10_c": round(float(beta[2]), 4), "log_run80_h": round(float(beta[3]), 4)},
        "loso_r2_log": round(r2, 3),
        "loso_mae": round(float(err.mean()), 3), "constant_mae": round(float(err0.mean()), 3),
        "loso_within_10pct": round(float((err / d.p_star <= 0.10).mean()), 3),
        "constant_within_10pct": round(float((err0 / d.p_star <= 0.10).mean()), 3),
        "ochre_transfer": {
            "spearman": round(screen.spearman(og.screen, og.p_star_hourly), 3),
            "median_ratio_screen_over_actual": round(float((og.screen / og.p_star_hourly).median()), 3),
            "mae": round(float((og.screen - og.p_star_hourly).abs().mean()), 3),
        },
        "hourly_over_15min_p_star": [round(float((og.p_star_hourly / og.p_star_15min).min()), 3),
                                     round(float((og.p_star_hourly / og.p_star_15min).max()), 3)],
        "hourly_over_15min_median": round(float((og.p_star_hourly / og.p_star_15min).median()), 3),
        "hourly_over_15min_needed_nameplate": [round(float(og.needed_ratio.min()), 3), round(float(og.needed_ratio.max()), 3)],
        "r2_in_sample_log": round(full, 3),
        "ambient_share_of_explained_variance": round(amb_shap / full, 3),
        "shape_share_of_explained_variance": round(1 - amb_shap / full, 3),
        "spiky_building_years": int(sum(len(s) for s in spiky_p)),
        "p_star_quantiles_spiky_only": ({f"p{q_}": round(float(np.percentile(np.concatenate(spiky_p), q_)), 3)
                                         for q_ in (5, 50, 95)} if spiky_p else None),
    }
    (ROOT / "results" / "building_aging.json").write_text(json.dumps(head, indent=2) + "\n")
    og.to_csv(ROOT / "results" / "building_aging_ochre_transfer.csv", index=False, float_format="%.5g")

    out = ROOT / "data" / "bdg2_meters"
    out.mkdir(exist_ok=True)
    arrays = {}
    for year, ids, sh, am, p in samples:
        arrays[f"{year}_ids"] = np.array(ids, dtype=str)
        arrays[f"{year}_shape"] = sh.astype(np.float32)
        arrays[f"{year}_ambient"] = am.astype(np.float32)
        arrays[f"{year}_p_star"] = p
    np.savez_compressed(out / "sample.npz", **arrays)
    (out / "SOURCE.txt").write_text(
        "Building Data Genome 2 (https://github.com/buds-lab/building-data-genome-project-2), CC BY-SA 4.0, commit "
        "9b97ccbe90096aff42ed4fd6493bf7ae692d7118.\n"
        f"electricity_cleaned.csv sha256 {ELEC_SHA256} (not redistributed; fetch it from the media URL in "
        "scripts/run_building_aging.py)\n"
        f"metadata sha256 {META_SHA256}; weather sha256 {WEATHER_SHA256}\n"
        f"sample.npz: {SAMPLE_N} randomly chosen building-years (seed {SEED}), each load divided by its own annual "
        "peak, with site air temperature and the p_star computed from them, kept so tests can recompute p_star. "
        "It is a derivative of BDG2 and stays under CC BY-SA 4.0.\n"
        f"sample.npz sha256 {hashlib.sha256((out / 'sample.npz').read_bytes()).hexdigest()}\n")
    print(json.dumps(head, indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:4])
