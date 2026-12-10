"""Track 5: does thermodynamics reproduce reported winter/summer generator capacity?

Units: operating units from data/generators/units.csv.gz within MAX_KM of a TMY3 station in
data/climate/tmy3_seasons.csv (nearest station wins). Reported ratio = net winter / net summer
capacity. Predicted ratio = model output at the station's winter rating condition over output at
its summer rating condition, for each technology's model and variant (src/ratinggap/generation.py).

Because predictions vary only by station, every test that compares climates is run on station
medians with a station-level bootstrap, never on units as if they were independent.

Outputs results/generation_units.csv.gz and results/generation_headline.json
"""

from __future__ import annotations

import itertools
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ratinggap import generation as g
from ratinggap import screen

ROOT = Path(__file__).resolve().parents[1]
MAX_KM = 150.0
KM_VARIANTS = (100.0, 150.0, 200.0)
FLAT_TOL = 0.001
MIN_UNITS_PER_STATION = 3
N_BOOT = 2000
SEED = 20261211

GROUPS = {
    "gas_turbine": lambda u: u.efd_code.isin(["CTG", "CTX"]),
    "oil_turbine": lambda u: u.efd_code.eq("CTO"),
    "combined_cycle": lambda u: u.efd_code.isin(["CCG", "CCX"]),
    "fossil_steam": lambda u: u.efd_code.isin(["STG", "STX"]) | u.reeds_tech.isin(["coaloldscr", "coalolduns", "coal-new"]),
    "nuclear": lambda u: u.reeds_tech.eq("nuclear"),
    "control_wind": lambda u: u.reeds_tech.eq("wind-ons"),
    "control_solar": lambda u: u.reeds_tech.isin(["upv", "dupv"]),
    "control_battery": lambda u: u.reeds_tech.eq("battery_li"),
}
THERMAL = ("gas_turbine", "oil_turbine", "combined_cycle", "fossil_steam", "nuclear")
TEMP_DEFS = {"typical": ("t_s_typ", "twb_s_typ", "t_w_typ", "twb_w_typ"), "extreme": ("t_s_hot", "twb_s_hot", "t_w_cold", "twb_w_cold")}
COOLING = ("wet_tower", "dry", "once_through")
CHOKE_FLOOR_K = g.K0 + 27.0


def load():
    u = pd.read_csv(ROOT / "data" / "generators" / "units.csv.gz")
    u = u[(u.summer_mw > 0) & (u.winter_mw > 0)].copy()
    u["group"] = None
    for name, rule in GROUPS.items():
        u.loc[rule(u) & u.group.isna(), "group"] = name
    u = u[u.group.notna()].copy()
    st = pd.read_csv(ROOT / "data" / "climate" / "tmy3_seasons.csv")
    lat, lon = np.radians(u.lat.to_numpy())[:, None], np.radians(u.lon.to_numpy())[:, None]
    slat, slon = np.radians(st.lat.to_numpy())[None, :], np.radians(st.lon.to_numpy())[None, :]
    a = np.sin((slat - lat) / 2) ** 2 + np.cos(lat) * np.cos(slat) * np.sin((slon - lon) / 2) ** 2
    km = 2 * 6371.0 * np.arcsin(np.sqrt(a))
    u["station"] = st.station.to_numpy()[km.argmin(axis=1)]
    u["km"] = km.min(axis=1)
    u["ratio"] = u.winter_mw / u.summer_mw
    u["flat"] = (u.ratio - 1).abs() < FLAT_TOL
    return u, st.set_index("station")


def predictions(group: str, c: pd.DataFrame) -> dict[str, pd.Series]:
    """Predicted winter/summer ratio per station for every variant of the group's model."""
    out = {}
    K0 = g.K0
    for tdef, (ts, wbs, tw, wbw) in TEMP_DEFS.items():
        if group in ("gas_turbine", "oil_turbine"):
            for gt in (g.FRAME, g.AERO, g.FRAME_FIXED_PI):
                out[f"{tdef}|{gt.name}"] = g.gas_turbine_power(gt, K0 + c[tw]) / g.gas_turbine_power(gt, K0 + c[ts])
        elif group in ("combined_cycle", "fossil_steam", "nuclear"):
            for cool, floor in itertools.product(COOLING, (False, True)):
                tcs = g.condenser_temp_k(cool, c[ts], c[wbs], c.t_s_mean)
                tcw = g.condenser_temp_k(cool, c[tw], c[wbw], c.t_w_mean)
                if floor:
                    tcs, tcw = np.maximum(tcs, CHOKE_FLOOR_K), np.maximum(tcw, CHOKE_FLOOR_K)
                key = f"{tdef}|{cool}|{'choke floor 27 C' if floor else 'no floor'}"
                if group == "combined_cycle":
                    out[key] = g.combined_cycle_power(g.FRAME, K0 + c[tw], tcw) / g.combined_cycle_power(g.FRAME, K0 + c[ts], tcs)
                else:
                    tm = g.TM_NUCLEAR_K if group == "nuclear" else g.TM_FOSSIL_K
                    out[key] = g.steam_power(tcw, tm) / g.steam_power(tcs, tm)
        else:
            out[f"{tdef}|no thermal model"] = pd.Series(1.0, index=c.index)
    return {k: pd.Series(np.asarray(v, float), index=c.index) for k, v in out.items()}


PRIMARY = {"gas_turbine": "typical|heavy-duty frame", "oil_turbine": "typical|heavy-duty frame",
           "combined_cycle": "typical|wet_tower|no floor", "fossil_steam": "typical|wet_tower|no floor",
           "nuclear": "typical|wet_tower|no floor"}


def slope_through_station_medians(sm: pd.DataFrame, rng) -> dict:
    x, y = sm.pred.to_numpy() - 1, sm.rep.to_numpy() - 1
    def fit(xx, yy):
        return float(np.polyfit(xx, yy, 1)[0]) if len(xx) > 2 and np.ptp(xx) > 0 else np.nan
    b = fit(x, y)
    boots = []
    for _ in range(N_BOOT):
        i = rng.integers(0, len(x), len(x))
        boots.append(fit(x[i], y[i]))
    boots = np.array(boots)
    boots = boots[np.isfinite(boots)]
    return {"slope": round(b, 3), "ci90": [round(float(np.quantile(boots, 0.05)), 3), round(float(np.quantile(boots, 0.95)), 3)],
            "spearman": round(screen.spearman(x, y), 3), "n_stations": int(len(x))}


def r2(y, x):
    return float(np.corrcoef(x, y)[0, 1] ** 2) if np.ptp(x) > 0 and np.ptp(y) > 0 else 0.0


def shapley_two(y, a, b):
    """Shapley split of linear R-squared between two predictors."""
    def fit_r2(cols):
        if not cols:
            return 0.0
        X = np.column_stack([np.ones(len(y))] + cols)
        beta, *_ = np.linalg.lstsq(X, y, rcond=None)
        res = y - X @ beta
        return float(1 - res.var() / y.var())
    full, ra, rb = fit_r2([a, b]), fit_r2([a]), fit_r2([b])
    return {"total": round(full, 3), "first": round(0.5 * (ra + full - rb), 3), "second": round(0.5 * (rb + full - ra), 3)}


def group_summary(u: pd.DataFrame, group: str, climate: pd.DataFrame, rng) -> tuple[dict, pd.DataFrame]:
    d = u[(u.group == group) & (u.km <= MAX_KM)].copy()
    preds = predictions(group, climate.loc[sorted(d.station.unique())])
    pk = PRIMARY.get(group, next(iter(preds)))
    d["pred"] = d.station.map(preds[pk])
    allp = pd.DataFrame({k: d.station.map(v) for k, v in preds.items()})
    d["pred_min"], d["pred_max"] = allp.min(axis=1), allp.max(axis=1)
    nf = d[~d.flat]
    s = {"n_units": int(len(d)), "n_stations": int(d.station.nunique()), "mw_summer": round(float(d.summer_mw.sum())),
         "flat_share": round(float(d.flat.mean()), 3), "flat_share_mw": round(float(d[d.flat].summer_mw.sum() / d.summer_mw.sum()), 3),
         "reported_median_all": round(float(d.ratio.median()), 3),
         "reported_median_nonflat": round(float(nf.ratio.median()), 3) if len(nf) else None,
         "reported_q10_q90_nonflat": [round(float(nf.ratio.quantile(0.1)), 3), round(float(nf.ratio.quantile(0.9)), 3)] if len(nf) else None,
         "winter_below_summer_share": round(float((d.ratio < 1 - FLAT_TOL).mean()), 3),
         "primary_variant": pk, "predicted_median_primary": round(float(d.pred.median()), 3),
         "predicted_median_by_variant": {k: round(float(d.station.map(v).median()), 3) for k, v in preds.items()},
         "predicted_range_all_variants": [round(float(d.pred_min.min()), 3), round(float(d.pred_max.max()), 3)]}
    if group in THERMAL and len(nf) > 10:
        s["realized_share_of_predicted_uplift_nonflat_median"] = round(float(((nf.ratio - 1) / (nf.pred - 1)).median()), 3)
        s["realized_share_of_predicted_uplift_all_median"] = round(float(((d.ratio - 1) / (d.pred - 1)).median()), 3)
        sm_all = d.groupby("station").agg(rep=("ratio", "median"), pred=("pred", "first"), n=("ratio", "size"))
        sm_nf = nf.groupby("station").agg(rep=("ratio", "median"), pred=("pred", "first"), n=("ratio", "size"))
        sm_fl = d.groupby("station").agg(flat=("flat", "mean"), pred=("pred", "first"), n=("flat", "size"))
        s["station_fit_all_units"] = slope_through_station_medians(sm_all[sm_all.n >= MIN_UNITS_PER_STATION], rng)
        s["station_fit_nonflat_units"] = slope_through_station_medians(sm_nf[sm_nf.n >= MIN_UNITS_PER_STATION], rng)
        f = sm_fl[sm_fl.n >= MIN_UNITS_PER_STATION]
        s["flat_share_vs_predicted_spearman"] = round(screen.spearman(f.pred, f.flat), 3)
        # second limit 1: the generator's own nameplate (an electrical rating, not a thermodynamic one)
        cap = np.minimum(d.pred, d.nameplate_mw / d.summer_mw)
        s["predicted_winter_above_nameplate_share"] = round(float((d.pred * d.summer_mw > d.nameplate_mw).mean()), 3)
        s["realized_share_vs_nameplate_capped_nonflat_median"] = round(float(((nf.ratio - 1) / (cap[~d.flat] - 1)).median()), 3)
        s["flat_units_winter_over_nameplate_median"] = round(float((d[d.flat].winter_mw / d[d.flat].nameplate_mw).median()), 3)
        q = pd.qcut(d.summer_mw, 4, duplicates="drop")
        s["flat_share_by_size_quartile"] = {str(k): round(float(v), 3) for k, v in d.groupby(q, observed=True).flat.mean().items()}
        # second limit 2 (steam cycles): last-stage choking, as the 27 C condenser floor variant
        if group in ("fossil_steam", "nuclear", "combined_cycle"):
            fk = "typical|wet_tower|choke floor 27 C"
            pf = d.station.map(preds[fk])
            s["realized_share_vs_choke_floor_nonflat_median"] = round(float(((nf.ratio - 1) / (pf[~d.flat] - 1)).median()), 3)
        y = d.ratio.to_numpy()
        s["unit_r2_temperature_only"] = round(r2(y, d.pred.to_numpy()), 3)
        s["unit_r2_nameplate_capped_temperature"] = round(r2(y, cap.to_numpy()), 3)
        s["unit_r2_split_flat_vs_temperature"] = shapley_two(y, d.flat.to_numpy(float), d.pred.to_numpy())
        s["km_sensitivity"] = {}
        for km in KM_VARIANTS:
            dk = u[(u.group == group) & (u.km <= km)]
            pk_s = dk.station.map(predictions(group, climate.loc[sorted(dk.station.unique())])[pk])
            nfk = ~dk.flat
            s["km_sensitivity"][str(int(km))] = {
                "n_units": int(len(dk)), "flat_share": round(float(dk.flat.mean()), 3),
                "realized_share_nonflat_median": round(float(((dk.ratio[nfk] - 1) / (pk_s[nfk] - 1)).median()), 3)}
    return s, d


def main():
    rng = np.random.default_rng(SEED)
    u, climate = load()
    out, frames = {}, []
    for group in GROUPS:
        s, d = group_summary(u, group, climate, rng)
        out[group] = s
        frames.append(d.assign(group=group))
    units = pd.concat(frames)
    keep = ["unit_key", "group", "state", "station", "km", "summer_mw", "winter_mw", "nameplate_mw", "ratio", "flat",
            "pred", "pred_min", "pred_max"]
    units[keep].to_csv(ROOT / "results" / "generation_units.csv.gz", index=False, float_format="%.5g",
                       compression={"method": "gzip", "mtime": 0})
    head = {"max_km": MAX_KM, "flat_tolerance": FLAT_TOL, "stations": int(len(climate)),
            "seasons": "EIA: summer June 1 to September 30, winter December 1 to February 28",
            "groups": out}
    (ROOT / "results" / "generation_headline.json").write_text(json.dumps(head, indent=2) + "\n")
    for k, v in out.items():
        print(k, {kk: vv for kk, vv in v.items() if kk not in ("predicted_median_by_variant", "km_sensitivity")})


if __name__ == "__main__":
    main()
