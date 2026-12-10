"""Thermal inertia check on the consequence layer's steady-state exceedances.

Same pairs, brackets, azimuths and load shapes as scripts/run_consequence.py, at the demand
peak of 1.2 times the static rating, both operating rules. For every exceedance block the
conductor temperature is marched minute by minute (src/ratinggap/transient.py) with the
heat capacity of Drake at 0.8, 1.0 and 1.2 times the base estimate.

Compared with steady state on the same hours:
  hours      steady-state exceedance hours vs hours in which the conductor reaches 75 C at any minute
  time       steady-state hours vs minutes actually spent above 75 C
  severity   degree-hours above 75 C, and the peak temperature

Outputs results/transient_by_case.csv and results/transient_headline.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from ratinggap import aar, load_shape, physics, transient, weather
from ratinggap import static_error as se
from ratinggap.assets import DRAKE, DRAKE_HEAT_CAPACITY

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from run_consequence import BRACKETS, FLAGGED, PAIRS  # noqa: E402

PEAK_MULTIPLE = 1.2
HC_SCALES = (0.8, 1.0, 1.2)
RULES = ("static", "aar")
MIN_EXPOSED_DH = 100.0  # site-years with at least this many steady-state static degree-hours per line-year


def run_case(meta, df, case, az, frac) -> list[dict]:
    lines = aar.evaluate(meta, df, case, az)
    span = physics.make_span(case.conductor, case.eps, case.alpha, meta["latitude"], meta["longitude"],
                             meta["elevation_m"], az)
    wind, wdir = se._hourly_inputs(df, span, case.calm_ms, case.unknown_dir)
    time = df.time_utc.to_numpy()
    amb = df.ambient_c.to_numpy(float)
    ghi = df.ghi_wm2.to_numpy(float)
    slr, aar_r, dlr = lines.slr.to_numpy(), lines.aar.to_numpy(), lines.dlr.to_numpy()
    demand = PEAK_MULTIPLE * frac * slr
    cur = {r: np.minimum(demand, cap) for r, cap in (("static", slr), ("aar", aar_r))}
    exceed = {r: cur[r] > dlr for r in RULES}
    any_ex = exceed["static"] | exceed["aar"]
    cols = [(r, s) for r in RULES for s in HC_SCALES]
    acc = {c: {"minutes_over": 0.0, "degree_hours": 0.0, "peak_c": -np.inf, "hours_touching": 0} for c in cols}
    ss = {c: {"hours": int(exceed[c[0]].sum()), "degree_hours": 0.0, "peak_c": np.nan} for c in cols}
    if any_ex.any():
        model = physics.thermal_model(span, time, amb, wind, wdir, ghi_wm2=ghi)
        temp_ss = {r: np.asarray(model.compute_conductor_temperature(cur[r], min_temperature=amb, max_temperature=500.0,
                                                                     tolerance=0.05), float) for r in RULES}
        for c in cols:
            over = np.where(exceed[c[0]], temp_ss[c[0]] - case.tmax_c, 0.0)
            ss[c]["degree_hours"] = float(over.sum())
            ss[c]["peak_c"] = float(temp_ss[c[0]][exceed[c[0]]].max()) if exceed[c[0]].any() else np.nan
        for a, b in transient.blocks(any_ex):
            current = np.column_stack([cur[r][a:b] for r, _ in cols])
            t0 = np.array([temp_ss[r][a] for r, _ in cols])
            out = transient.simulate_block(span, time[a:b], amb[a:b], wind[a:b], wdir[a:b], ghi[a:b], current, t0,
                                           DRAKE_HEAT_CAPACITY, [s for _, s in cols], case.tmax_c)
            for j, c in enumerate(cols):
                acc[c]["minutes_over"] += float(out["minutes_over"][j])
                acc[c]["degree_hours"] += float(out["degree_hours"][j])
                acc[c]["peak_c"] = max(acc[c]["peak_c"], float(out["peak_c"][j]))
                acc[c]["hours_touching"] += int(out["hours_touching"][j])
    rows = []
    for c in cols:
        rows.append({"azimuth_deg": az, "rule": c[0], "hc_scale": c[1], "ss_hours": ss[c]["hours"],
                     "ss_degree_hours": ss[c]["degree_hours"], "ss_peak_c": ss[c]["peak_c"],
                     "tr_hours_over": acc[c]["minutes_over"] / 60.0, "tr_hours_touching": acc[c]["hours_touching"],
                     "tr_degree_hours": acc[c]["degree_hours"],
                     "tr_peak_c": acc[c]["peak_c"] if np.isfinite(acc[c]["peak_c"]) else np.nan})
    return rows


def main():
    models = {ba: load_shape.fit(ba) for ba in load_shape.TZ}
    tmy = {s.site_id: s for s in weather.load_manifest(which=None)}
    frames = []
    for ba, src, sid, year in PAIRS:
        meta, df = weather.load_site(tmy[sid]) if src == "tmy3" else weather.load_bdg2(sid, year)
        frac = load_shape.load_fraction(models[ba], df.time_utc.to_numpy(), df.ambient_c.to_numpy())
        for b, kw in BRACKETS.items():
            case = se.Case(DRAKE, 0.5, 0.5, 75.0, **kw)
            rows = [r for az in se.AZIMUTHS_DEG for r in run_case(meta, df, case, az, frac)]
            d = pd.DataFrame(rows)
            g = d.groupby(["rule", "hc_scale"]).agg(
                ss_hours=("ss_hours", "sum"), ss_degree_hours=("ss_degree_hours", "sum"), ss_peak_c=("ss_peak_c", "max"),
                tr_hours_over=("tr_hours_over", "sum"), tr_hours_touching=("tr_hours_touching", "sum"),
                tr_degree_hours=("tr_degree_hours", "sum"), tr_peak_c=("tr_peak_c", "max")).reset_index()
            n_lines = d.azimuth_deg.nunique()
            for col in ("ss_hours", "ss_degree_hours", "tr_hours_over", "tr_hours_touching", "tr_degree_hours"):
                g[col] = g[col] / n_lines  # per line-year
            g.insert(0, "bracket", b); g.insert(0, "year", str(year)); g.insert(0, "site_id", sid)
            g.insert(0, "source", src); g.insert(0, "ba", ba)
            frames.append(g)
        print(ba, sid, year, flush=True)
    res = pd.concat(frames, ignore_index=True)
    res.to_csv(ROOT / "results" / "transient_by_case.csv", index=False, float_format="%.6f")
    write_headline(res)


def write_headline(res: pd.DataFrame) -> None:
    clean = res[~res.site_id.isin(FLAGGED) & (res.ss_hours > 0)]
    base = clean[clean.hc_scale == 1.0]

    def rng(s, nd=2):
        s = pd.Series(s).replace([np.inf, -np.inf], np.nan).dropna()
        return [round(float(s.min()), nd), round(float(s.max()), nd)] if len(s) else None

    h = {"case": f"consequence layer at {PEAK_MULTIPLE} x static demand peak; Drake heat capacity "
                 f"{DRAKE_HEAT_CAPACITY.per_metre(20.0):.0f} J/m/K at 20 C, scaled {HC_SCALES}; {transient.DT_S:.0f} s steps",
         "flagged_excluded": list(FLAGGED)}
    for b in BRACKETS:
        for r in RULES:
            q = base[(base.bracket == b) & (base.rule == r)]
            qa = clean[(clean.bracket == b) & (clean.rule == r)]
            h[f"{b}_{r}"] = {
                "n_site_years": int(len(q)),
                "time_over_ratio_transient_to_steady": rng(q.tr_hours_over / q.ss_hours),
                "time_over_ratio_across_heat_capacity": rng(qa.tr_hours_over / qa.ss_hours),
                "hours_touching_ratio": rng(q.tr_hours_touching / q.ss_hours),
                "degree_hours_ratio": rng(q.tr_degree_hours / q.ss_degree_hours),
                "peak_c_steady_max": round(float(q.ss_peak_c.max()), 1),
                "peak_c_transient_max": round(float(q.tr_peak_c.max()), 1),
            }
        k = ["site_id", "year"]
        st = base[(base.bracket == b) & (base.rule == "static")].set_index(k)
        aa = base[(base.bracket == b) & (base.rule == "aar")].set_index(k)
        both = st.index.intersection(aa.index)
        st, aa = st.loc[both], aa.loc[both]
        keep = st.ss_degree_hours > 0
        h[f"{b}_aar_over_static_degree_hours"] = {
            "steady": rng((aa.ss_degree_hours / st.ss_degree_hours)[keep]),
            "transient": rng((aa.tr_degree_hours / st.tr_degree_hours)[keep & (st.tr_degree_hours > 0)]),
            "exposed_min_static_degree_hours": MIN_EXPOSED_DH,
            "steady_exposed": rng((aa.ss_degree_hours / st.ss_degree_hours)[st.ss_degree_hours >= MIN_EXPOSED_DH]),
            "transient_exposed": rng((aa.tr_degree_hours / st.tr_degree_hours)[st.ss_degree_hours >= MIN_EXPOSED_DH]),
            "n_exposed": int((st.ss_degree_hours >= MIN_EXPOSED_DH).sum()),
            "per_site_year": {f"{a}_{y}": [round(float(aa.loc[(a, y)].ss_degree_hours / st.loc[(a, y)].ss_degree_hours), 2),
                                            round(float(aa.loc[(a, y)].tr_degree_hours / st.loc[(a, y)].tr_degree_hours), 2)]
                              for a, y in st.index[keep & (st.tr_degree_hours > 0)]},
        }
    (ROOT / "results" / "transient_headline.json").write_text(json.dumps(h, indent=2) + "\n")
    print(json.dumps(h, indent=2))


if __name__ == "__main__":
    if "--headline-only" in sys.argv:
        r = pd.read_csv(ROOT / "results" / "transient_by_case.csv", dtype={"year": str})
        r.loc[r.ss_peak_c == -np.inf, "ss_peak_c"] = np.nan
        r.to_csv(ROOT / "results" / "transient_by_case.csv", index=False, float_format="%.6f")
        write_headline(r)
    else:
        main()
