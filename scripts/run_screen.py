"""Out-of-sample screen: fit on seven TMY3 sites, score on 18 station-years it never saw.

Training target: pessimistic static unsafe share (calm = 0 m/s) for Drake 75 C, e = a = 0.5,
four azimuths pooled, from results/static_error_by_case.csv.
Holdout targets, same case, from results/actual_year_by_case.csv:
  bdg2   10 airport station-years, "pessimistic_calm_only" (calm = 0, unknown direction
         perpendicular), which is the TMY3 treatment like for like
  nsrdb  8 reanalysis station-years, wind log-law corrected to 10 m (no calm reports exist)
Baselines scored the same way: calm share alone (w0 = 0, no heat condition) and mean ambient.

Outputs results/screen.json
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ratinggap import screen, weather

ROOT = Path(__file__).resolve().parents[1]
FAR_KM = 200.0  # holdout station-years farther than this from every training site


def frames_and_targets():
    se_ = pd.read_csv(ROOT / "results" / "static_error_by_case.csv")
    tr = se_[(se_.conductor == "drake") & (se_.surface == "eps_alpha_0.5") & (se_.calm_treatment == "calm_0")]
    ay = pd.read_csv(ROOT / "results" / "actual_year_by_case.csv", dtype={"year": str})
    frames, y_train, y_test, group, where = {}, {}, {}, {}, {}
    for s in weather.load_manifest(which="headline"):
        meta, frames[f"tmy3:{s.site_id}"] = weather.load_site(s)
        where[f"tmy3:{s.site_id}"] = (meta["latitude"], meta["longitude"])
        y_train[f"tmy3:{s.site_id}"] = float(tr[tr.site_id == s.site_id].unsafe_share.iloc[0])
    for r in ay[(ay.source == "bdg2") & (ay.bracket == "pessimistic_calm_only")].itertuples():
        k = f"bdg2:{r.site_id}:{r.year}"
        meta, frames[k] = weather.load_bdg2(r.site_id, int(r.year))
        where[k] = (meta["latitude"], meta["longitude"])
        y_test[k], group[k] = float(r.unsafe_share), "bdg2"
    for r in ay[(ay.source == "nsrdb") & (ay.wind_height == "10m_loglaw")].itertuples():
        k = f"nsrdb:{r.site_id}:2017"
        meta, frames[k] = weather.load_nsrdb(r.site_id, to_height_m=10)
        where[k] = (meta["latitude"], meta["longitude"])
        y_test[k], group[k] = float(r.unsafe_share), "nsrdb"
    return frames, pd.Series(y_train), pd.Series(y_test), pd.Series(group), where


def baseline_fit(x_train, y_train, x_test):
    return pd.Series(screen._slope(x_train.to_numpy(), y_train.to_numpy()) * x_test.to_numpy(), index=x_test.index)


def main():
    frames, y_train, y_test, group, where = frames_and_targets()
    near_km = {k: min(screen.haversine_km(*where[k], *where[j]) for j in y_train.index) for k in y_test.index}
    far = [k for k in y_test.index if near_km[k] > FAR_KM]
    feats = screen.feature_table(frames)
    tr_feats = feats[feats.key.isin(y_train.index)]
    s = screen.fit(tr_feats, y_train)
    pred = screen.predict(s, feats)

    calm = pd.Series({k: screen.feature(df, 0.0, -100.0) for k, df in frames.items()})
    tmean = pd.Series({k: float(df.ambient_c.mean()) for k, df in frames.items()})
    calm_pred = baseline_fit(calm[y_train.index], y_train, calm[y_test.index])
    # mean-ambient baseline is rank-only: a linear fit through the origin is meaningless for temperature
    out = {
        "screen": {"w0_ms": s.w0, "t0_c": s.t0, "slope": round(s.slope, 4), "train_loo_mae": round(s.loo_mae, 4),
                   "train_n": int(len(y_train))},
        "holdout_all": screen.score(pred, y_test, with_p=True),
        "holdout_far": {**screen.score(pred, y_test[far], with_p=True), "km_threshold": FAR_KM,
                        "keys": [k for k in far]},
        "holdout_bdg2": screen.score(pred, y_test[group == "bdg2"]),
        "holdout_nsrdb": screen.score(pred, y_test[group == "nsrdb"]),
        "baseline_calm_share_all": screen.score(calm_pred, y_test),
        "baseline_mean_ambient_spearman_all": round(screen.spearman(tmean[y_test.index], y_test), 3),
        "per_station_year": {k: {"truth": round(float(y_test[k]), 4), "screen": round(float(pred[k]), 4),
                                 "km_to_nearest_training_site": round(near_km[k])}
                             for k in y_test.index},
        "grid_loo_mae_top5": [],
    }
    # report how sharp the choice was: the five best threshold pairs by training LOO error
    cand = []
    for (w, t), g in tr_feats.groupby(["w0", "t0"]):
        sub = g.set_index("key").loc[y_train.index]
        one = screen.fit(sub.reset_index(), y_train)
        cand.append((one.loo_mae, w, t))
    out["grid_loo_mae_top5"] = [{"w0_ms": w, "t0_c": t, "loo_mae": round(m, 4)} for m, w, t in sorted(cand)[:5]]
    (ROOT / "results" / "screen.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
