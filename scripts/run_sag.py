"""Track 1d: what an overheated hour does to clearance.

Prediction stated and pushed before this script existed: notes/predictions.md, session 9.

Reruns the session 3 consequence cases (same weather, load shapes, brackets and rules) with the
temperature of every overheated line-hour collected, checks those hours reproduce
results/consequence_by_case.csv, and turns each hour's conductor temperature into extra sag:
sag at that temperature less sag at 75 deg C, the design point, for a level Drake span
(src/ratinggap/sag.py). The main case is a 300 m span at 20% of rated strength at 15 deg C with
no creep; variants change one assumption at a time.

    python scripts/run_sag.py

Outputs results/sag_by_case.csv and results/sag.json
"""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_consequence as rc  # noqa: E402
from ratinggap import consequence, load_shape, weather  # noqa: E402
from ratinggap import static_error as se  # noqa: E402
from ratinggap.assets import DRAKE  # noqa: E402
from ratinggap.sag import DRAKE_SPAN  # noqa: E402
from ratinggap.screen import spearman  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DESIGN_C = 75.0
BIN_M = 0.3  # a reporting bin (about one foot), not a clearance standard
VARIANTS = {
    "main": DRAKE_SPAN,
    "creep_15c": replace(DRAKE_SPAN, creep_equiv_c=15.0),
    "creep_25c": replace(DRAKE_SPAN, creep_equiv_c=25.0),
    "span_200m": replace(DRAKE_SPAN, span_m=200.0),
    "span_400m": replace(DRAKE_SPAN, span_m=400.0),
    "tension_15pct": replace(DRAKE_SPAN, everyday_frac=0.15),
    "tension_25pct": replace(DRAKE_SPAN, everyday_frac=0.25),
    "wire_moduli_guo": replace(DRAKE_SPAN, e_al_pa=69.0e9, e_st_pa=196.0e9),
    "steel_alpha_12": replace(DRAKE_SPAN, alpha_st=12.0e-6),
}
GRID = np.arange(DESIGN_C, 160.0001, 0.05)


def extra_sag_tables() -> dict:
    """Extra sag over the 75 deg C sag on a fine temperature grid, per variant (interpolated per hour)."""
    out = {}
    for name, sp in VARIANTS.items():
        sag = sp.sag_m(GRID)
        out[name] = sag - sag[0]
    return out


def collect() -> tuple[pd.DataFrame, list[dict]]:
    models = {ba: load_shape.fit(ba) for ba in load_shape.TZ}
    tmy = {s.site_id: s for s in weather.load_manifest(which=None)}
    cases = []
    for ba, src, sid, year in rc.PAIRS:
        meta, df = weather.load_site(tmy[sid]) if src == "tmy3" else weather.load_bdg2(sid, year)
        frac = load_shape.load_fraction(models[ba], df.time_utc.to_numpy(), df.ambient_c.to_numpy())
        for b, kw in rc.BRACKETS.items():
            case = se.Case(DRAKE, 0.5, 0.5, DESIGN_C, **kw)
            temps = {}
            for az in se.AZIMUTHS_DEG:
                consequence.evaluate(meta, df, case, az, frac, temps_out=temps)
            for m in (1.0, 1.2):
                for rule in ("static", "aar"):
                    t = np.concatenate([temps[(m, rule, az)] for az in se.AZIMUTHS_DEG])
                    cases.append({"ba": ba, "source": src, "site_id": sid, "year": str(year), "bracket": b,
                                  "peak_multiple": m, "rule": rule, "n_lines": len(se.AZIMUTHS_DEG),
                                  "steps_per_line": len(df), "temps": t})
        print(ba, sid, year, flush=True)
    return pd.DataFrame([{k: v for k, v in c.items() if k != "temps"} for c in cases]), cases


def main() -> None:
    meta, cases = collect()
    tables = extra_sag_tables()
    rows = []
    for c in cases:
        per_line_year = 8760.0 / c["steps_per_line"] / c["n_lines"]
        t = c["temps"]
        r = {k: v for k, v in c.items() if k != "temps"}
        r["exceed_hours_per_line_year"] = len(t) * per_line_year
        r["degree_hours_per_line_year"] = float((t - DESIGN_C).sum()) * per_line_year
        r["max_temp_c"] = float(t.max()) if len(t) else np.nan
        for name, tab in tables.items():
            x = np.interp(t, GRID, tab) if len(t) else np.zeros(0)
            r[f"max_extra_sag_m_{name}"] = float(x.max()) if len(t) else 0.0
            r[f"metre_hours_per_line_year_{name}"] = float(x.sum()) * per_line_year
            r[f"hours_over_{BIN_M}m_per_line_year_{name}"] = float((x > BIN_M).sum()) * per_line_year
        rows.append(r)
    d = pd.DataFrame(rows)

    # the collected hours must reproduce session 3
    ref = pd.read_csv(ROOT / "results" / "consequence_by_case.csv", dtype={"year": str})
    k = ["site_id", "year", "bracket", "peak_multiple", "rule"]
    chk = d.merge(ref[k + ["exceed_hours_per_line_year", "degree_hours_per_line_year"]], on=k, suffixes=("", "_ref"))
    assert len(chk) == len(d)
    for col in ("exceed_hours_per_line_year", "degree_hours_per_line_year"):
        if not np.allclose(chk[col], chk[f"{col}_ref"], rtol=1e-5, atol=1e-5):
            raise SystemExit(f"collected hours do not reproduce results/consequence_by_case.csv ({col})")
    d.to_csv(ROOT / "results" / "sag_by_case.csv", index=False, float_format="%.6g")

    clean = d[~d.site_id.isin(rc.FLAGGED)]
    worst = clean.loc[clean.max_temp_c.idxmax()]
    t_w = float(worst.max_temp_c)
    sp = DRAKE_SPAN
    knees = {n: round(VARIANTS[n].knee_point_c(), 1) for n in VARIANTS}
    extra_w = {n: round(float(VARIANTS[n].sag_m(t_w)[0] - VARIANTS[n].sag_m(DESIGN_C)[0]), 3) for n in VARIANTS}
    linear_w = {n: round(float(VARIANTS[n].sag_m(t_w, knee=False)[0] - VARIANTS[n].sag_m(DESIGN_C, knee=False)[0]), 3)
                for n in ("main", "creep_15c", "creep_25c")}
    creep_add_75 = {n: round(float(VARIANTS[n].sag_m(DESIGN_C)[0] - sp.sag_m(DESIGN_C)[0]), 3) for n in ("creep_15c", "creep_25c")}
    pos = clean[clean.exceed_hours_per_line_year > 0]
    rho = spearman(pos.degree_hours_per_line_year, pos.metre_hours_per_line_year_main)
    rho_creep = spearman(pos.degree_hours_per_line_year, pos.metre_hours_per_line_year_creep_25c)
    a12 = clean[(clean.peak_multiple == 1.2) & (clean.rule == "aar")].set_index(["site_id", "year", "bracket"])
    s12 = clean[(clean.peak_multiple == 1.2) & (clean.rule == "static")].set_index(["site_id", "year", "bracket"])
    both = s12.metre_hours_per_line_year_main > 0
    ratio = (a12.metre_hours_per_line_year_main / s12.metre_hours_per_line_year_main)[both]

    def by_rule(col):
        g = clean[clean.peak_multiple == 1.2].groupby(["bracket", "rule"])[col]
        return {f"{b}_{r}": [round(float(v.min()), 2), round(float(v.median()), 2), round(float(v.max()), 2)]
                for (b, r), v in g}

    h = {
        "span": {"span_m": sp.span_m, "everyday_tension_kn": round(sp.everyday_tension_n / 1e3, 2),
                 "composite_modulus_gpa": round(sp.ea_n / (sp.area_al_m2 + sp.area_st_m2) / 1e9, 1),
                 "composite_alpha_per_million": round(sp.composite_alpha * 1e6, 2),
                 "sag_at_15c_m": round(float(sp.sag_m(15.0)[0]), 3), "sag_at_75c_m": round(float(sp.sag_m(DESIGN_C)[0]), 3),
                 "source": sp.source},
        "n_cases": int(len(d)), "flagged_excluded": list(rc.FLAGGED),
        "worst_clean_hour": {"site_id": worst.site_id, "year": worst.year, "bracket": worst.bracket,
                             "rule": worst.rule, "peak_multiple": float(worst.peak_multiple), "temp_c": round(t_w, 1)},
        "worst_hour_extra_sag_m": extra_w,
        "worst_hour_extra_sag_m_ignoring_knee": linear_w,
        "knee_point_c": knees,
        "creep_sag_added_at_75c_m": creep_add_75,
        "crept_line_worst_hour_below_as_strung_design_m": {
            n: round(float(VARIANTS[n].sag_m(t_w)[0] - sp.sag_m(DESIGN_C)[0]), 3) for n in ("creep_15c", "creep_25c")},
        "peak12_max_extra_sag_m_min_median_max": by_rule("max_extra_sag_m_main"),
        "peak12_metre_hours_per_line_year_min_median_max": by_rule("metre_hours_per_line_year_main"),
        f"peak12_hours_over_{BIN_M}m_per_line_year_min_median_max": by_rule(f"hours_over_{BIN_M}m_per_line_year_main"),
        "aar_over_static_metre_hours_peak12": [round(float(ratio.min()), 2), round(float(ratio.median()), 2),
                                               round(float(ratio.max()), 2), int(len(ratio))],
        "spearman_degree_hours_vs_metre_hours": {"main": round(rho, 4), "creep_25c": round(rho_creep, 4),
                                                 "n_cases": int(len(pos))},
    }
    kdrop = knees["main"] - knees["creep_15c"]
    over_vs_creep = extra_w["main"] / creep_add_75["creep_15c"]
    h["creep_15c_knee_drop_c"] = round(kdrop, 1)
    h["worst_hour_over_temperature_sag_over_creep_15c_sag"] = round(over_vs_creep, 2)
    h["prediction_scoring"] = {
        "1_worst_extra_0_5_to_1_2_m": bool(0.5 <= extra_w["main"] <= 1.2),
        "2_knee_above_hottest_hour": bool(knees["main"] > t_w),
        "2_ignoring_knee_moves_worst_extra_under_1pct": bool(abs(linear_w["main"] / extra_w["main"] - 1) < 0.01),
        "2_creep_15c_lowers_knee_20_to_40c": bool(20.0 <= kdrop <= 40.0),
        "3_spearman_at_least_0_95": bool(rho >= 0.95),
        "3_falsified_below_0_90": bool(rho < 0.90),
        "4_over_temperature_1_5_to_3_times_creep": bool(1.5 <= over_vs_creep <= 3.0),
    }
    (ROOT / "results" / "sag.json").write_text(json.dumps(h, indent=2) + "\n")
    print(json.dumps(h, indent=2))


if __name__ == "__main__":
    main()
