"""Paper figures, drawn only from files in results/ (run the track scripts first).

Writes figures/fig*.png (200 dpi) and figures/fig*.svg. Colours are the reference categorical
palette of the dataviz method used here, in fixed slot order; text stays in text inks; one
y-axis per panel. Each figure's data is also written as figures/fig*_data.csv so the numbers
behind every mark can be read without the image.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results"
OUT = ROOT / "figures"
SLOT = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
NICE = {"phoenix": "Phoenix", "houston": "Houston", "duluth": "Duluth", "oklahoma_city": "Oklahoma City",
        "san_francisco": "San Francisco", "denver": "Denver", "helena": "Helena", "orlando": "Orlando",
        "tempe_az": "Tempe", "orlando_fl": "Orlando", "austin_tx": "Austin", "minneapolis_mn": "Minneapolis",
        "berkeley_ca": "Berkeley", "bondville_il": "Bondville IL", "desert_rock_nv": "Desert Rock NV",
        "fort_peck_mt": "Fort Peck MT", "goodwin_creek_ms": "Goodwin Creek MS", "sioux_falls_sd": "Sioux Falls SD",
        "table_mountain_co": "Table Mountain CO", "golden_co": "Golden CO", "lamont_ok": "Lamont OK"}

plt.rcParams.update({
    "font.family": ["Inter", "DejaVu Sans"], "font.size": 9, "axes.edgecolor": INK2, "axes.labelcolor": INK,
    "xtick.color": INK2, "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "axes.axisbelow": True,
    "legend.frameon": False, "savefig.facecolor": "white", "figure.facecolor": "white",
    "svg.hashsalt": "ratinggap",  # stable element ids, so a rebuild leaves the SVGs byte-identical
})


def name(key: str) -> str:
    """'orlando_fl_2017' -> 'Orlando 2017'; longest site key wins, so 'orlando_fl' beats 'orlando'."""
    for k in sorted(NICE, key=len, reverse=True):
        if key.startswith(k):
            rest = key[len(k):].strip("_").replace("_", " ")
            return f"{NICE[k]} {rest}".strip()
    return key


def pct_axis(axis, decimals_below_one: bool = True):
    def fmt(v, _):
        if v <= 0:
            return ""
        return f"{v:g}%" if v >= 1 or not decimals_below_one else f"{v:.2g}%"
    axis.set_major_formatter(matplotlib.ticker.FuncFormatter(fmt))


def save(fig, stem: str, data: pd.DataFrame) -> None:
    OUT.mkdir(exist_ok=True)
    fig.savefig(OUT / f"{stem}.png", dpi=200, bbox_inches="tight")
    fig.savefig(OUT / f"{stem}.svg", bbox_inches="tight", metadata={"Date": None})
    data.to_csv(OUT / f"{stem}_data.csv", index=False, float_format="%.6g")
    plt.close(fig)


def fig1_static_bracket():
    s = pd.read_csv(RES / "static_error_by_case.csv")
    s = s[(s.conductor == "drake") & (s.surface == "eps_alpha_0.5")]
    tm = s.pivot_table(index="site_id", columns="calm_treatment", values="unsafe_share").reset_index()
    rows = [{"label": f"{name(r.site_id)} TMY3", "source": "Typical year (TMY3)", "lo": r["calm_1.03"], "hi": r["calm_0"]}
            for _, r in tm.iterrows()]
    a = pd.read_csv(RES / "actual_year_by_case.csv", dtype={"year": str})
    b = a[a.source == "bdg2"].pivot_table(index=["site_id", "year"], columns="bracket", values="unsafe_share").reset_index()
    rows += [{"label": f"{name(r.site_id)} {r.year}", "source": "Airport station", "lo": r["optimistic"], "hi": r["pessimistic"]}
             for _, r in b.iterrows()]
    n = a[(a.source == "nsrdb") & (a.wind_height == "10m_loglaw")]
    rows += [{"label": f"{name(r.site_id)} 2017", "source": "Reanalysis (NSRDB)", "lo": r.unsafe_share, "hi": r.unsafe_share}
             for r in n.itertuples()]
    d = pd.DataFrame(rows).sort_values("hi").reset_index(drop=True)
    colours = {"Typical year (TMY3)": SLOT[0], "Airport station": SLOT[1], "Reanalysis (NSRDB)": SLOT[2]}
    fig, ax = plt.subplots(figsize=(6.2, 6.4))
    for i, r in d.iterrows():
        c = colours[r.source]
        if r.hi > r.lo:
            ax.plot([100 * r.lo, 100 * r.hi], [i, i], color=c, lw=2, solid_capstyle="round")
        ax.plot([100 * r.hi], [i], "o", color=c, ms=5)
        if r.hi > r.lo:
            ax.plot([100 * r.lo], [i], "o", mfc="white", mec=c, ms=5, mew=1.5)
    ax.set_yticks(range(len(d)), d.label, fontsize=7.5)
    ax.set_xlabel("Line-hours where the static rating exceeds the weather-true rating (%)")
    ax.grid(axis="y", visible=False)
    for lab, c in colours.items():
        ax.plot([], [], "o-", color=c, lw=2, ms=5, label=lab)
    ax.legend(loc="lower right", fontsize=8)
    ax.text(0.99, 0.30, "filled: calm reported as 0 m/s\nopen: calm at the 1.03 m/s threshold",
            transform=ax.transAxes, ha="right", fontsize=7.5, color=INK2)
    ax.set_title("Static rating error by site-year: Drake at 75 C, four line azimuths", loc="left", fontsize=10, color=INK)
    save(fig, "fig1_static_unsafe_bracket", d)


def fig2_aar_vs_static():
    a = pd.read_csv(RES / "aar_by_case.csv", dtype={"year": str})
    flagged = set(json.loads((RES / "aar_headline.json").read_text())["flagged"])
    a["key"] = a.site_id + "_" + a.year.astype(str)
    d = a[a.bracket.isin(["pessimistic", "point"]) & ~a.key.isin(flagged)].copy()
    d["label"] = [f"{name(s)} {y if y != 'TMY3' else 'TMY3'}" for s, y in zip(d.site_id, d.year)]
    d = d.sort_values("aar_unsafe_share").reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(6.2, 5.6))
    for i, r in d.iterrows():
        ax.plot([100 * max(r.static_unsafe_share, 2e-4), 100 * r.aar_unsafe_share], [i, i], color=GRID, lw=2, zorder=1)
    ax.scatter(100 * d.static_unsafe_share.clip(lower=2e-4), d.index, color=SLOT[0], s=26, zorder=2, label="Static rating")
    ax.scatter(100 * d.aar_unsafe_share, d.index, color=SLOT[1], s=26, zorder=2, label="Ambient-adjusted rating (Order 881)")
    for i, r in d.iterrows():
        ax.text(100 * r.aar_unsafe_share * 1.12, i, f"{100 * r.night_share_of_aar_unsafe:.0f}% at night", va="center",
                fontsize=6.5, color=INK2)
    ax.set_xscale("log")
    ax.set_xlim(0.02, 90)
    pct_axis(ax.xaxis)
    ax.set_yticks(range(len(d)), d.label, fontsize=7.5)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Line-hours above the weather-true rating (log scale; station calms read as 0 m/s)")
    ax.legend(loc="upper center", bbox_to_anchor=(0.45, -0.1), ncol=2, fontsize=8)
    ax.set_title("AAR is unsafe far more often than the static rule, mostly at night", loc="left", fontsize=10, color=INK)
    save(fig, "fig2_aar_vs_static", d[["label", "source", "static_unsafe_share", "aar_unsafe_share", "night_share_of_aar_unsafe"]])


def fig3_peak_headroom():
    h = json.loads((RES / "consequence_headline.json").read_text())
    rows = [{"label": name(k), **v} for k, v in h["peak_hours_pessimistic"].items() if not k.startswith("austin")]
    d = pd.DataFrame(rows).sort_values("dlr_uplift_peak").reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(6.2, 3.4))
    series = [("aar_uplift_all", "AAR, all hours", SLOT[0]), ("aar_uplift_peak", "AAR, top 5% demand hours", SLOT[1]),
              ("dlr_uplift_peak", "Weather-true rating, top 5% demand hours", SLOT[2])]
    for col, lab, c in series:
        ax.scatter(100 * d[col], d.index, color=c, s=30, label=lab, zorder=2)
    ax.set_yticks(range(len(d)), d.label, fontsize=8)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Mean rating above the static rating (%)")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=1, fontsize=8)
    ax.set_title("AAR headroom shrinks when demand peaks", loc="left", fontsize=10, color=INK)
    save(fig, "fig3_peak_headroom", d)


def fig4_transformer_duration():
    g = pd.read_csv(RES / "transformer_grid.csv")
    g = g[(g.variant == "base") & (g.peak_pu == 1.2)]
    order = g[g.hours == 2].sort_values("season_ratio", ascending=False).site_id.tolist()
    fig, ax = plt.subplots(figsize=(6.2, 3.8))
    for i, s in enumerate(order):
        q = g[g.site_id == s].sort_values("hours")
        ax.plot(q.hours, q.season_ratio, "-o", color=SLOT[i], lw=2, ms=4)
        ax.text(12.4, q.season_ratio.iloc[-1], NICE[s], va="center", fontsize=8, color=INK)
    ax.set_yscale("log")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}"))
    ax.set_xticks([2, 4, 8, 12])
    ax.set_xlim(1.5, 14.8)
    ax.set_xlabel("Length of the daily 120% peak (hours)")
    ax.set_ylabel("Hot-week aging / cold-week aging")
    ax.set_title("A longer peak erases much of the winter advantage", loc="left", fontsize=10, color=INK)
    save(fig, "fig4_transformer_season_ratio", g[["site_id", "hours", "season_ratio", "aging_hot", "aging_cold"]])


def fig5_generators():
    u = pd.read_csv(RES / "generation_units.csv.gz")
    d = u[u.group == "gas_turbine"]
    nf = d[~d.flat].groupby("station").agg(reported=("ratio", "median"), predicted=("pred", "first"), n=("ratio", "size"))
    al = d.groupby("station").agg(reported=("ratio", "median"), predicted=("pred", "first"), n=("ratio", "size"))
    nf, al = nf[nf.n >= 3], al[al.n >= 3]
    fig, ax = plt.subplots(figsize=(4.8, 4.4))
    lim = [0.98, 1.45]
    ax.plot(lim, lim, color=INK2, lw=1, ls="--")
    ax.text(1.44, 1.415, "reported = predicted", fontsize=7.5, color=INK2, ha="right")
    ax.scatter(al.predicted, al.reported, s=10 + 2 * np.sqrt(al.n) * 4, color=SLOT[1], alpha=0.85, label="All units",
               edgecolor="white", lw=0.8)
    ax.scatter(nf.predicted, nf.reported, s=10 + 2 * np.sqrt(nf.n) * 4, color=SLOT[0], alpha=0.85,
               label="Units whose winter and summer values differ", edgecolor="white", lw=0.8)
    ax.set_xlim(*lim)
    ax.set_ylim(*lim)
    ax.set_aspect("equal")
    ax.set_xlabel("Predicted winter / summer capacity (Brayton model)")
    ax.set_ylabel("Reported winter / summer capacity (station median)")
    ax.legend(loc="upper left", fontsize=7.5)
    ax.set_title("Gas turbines carry a fraction of the\nthermodynamic winter gain", loc="left", fontsize=10, color=INK)
    out = pd.concat([nf.assign(set="nonflat"), al.assign(set="all")]).reset_index()
    save(fig, "fig10_gas_turbine_seasonal", out)


def fig6_screen():
    s = json.loads((RES / "screen.json").read_text())
    d = pd.DataFrame([{"key": k, **v} for k, v in s["per_station_year"].items()])
    d["source"] = np.where(d.key.str.startswith("bdg2"), "Airport station", "Reanalysis (NSRDB)")
    fig, ax = plt.subplots(figsize=(4.8, 4.4))
    lim = [0.0005, 0.2]
    ax.plot(lim, lim, color=INK2, lw=1, ls="--")
    for src, c in (("Airport station", SLOT[1]), ("Reanalysis (NSRDB)", SLOT[2])):
        q = d[d.source == src]
        ax.scatter(q.truth.clip(lower=lim[0]), q.screen, color=c, s=30, label=src, edgecolor="white", lw=0.8)
    ax.set_xscale("log"); ax.set_yscale("log")
    ax.set_xlim(*lim); ax.set_ylim(*lim)
    d["truth_pct"], d["screen_pct"] = 100 * d.truth, 100 * d.screen
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{100 * v:g}%"))
    ax.set_xlabel("Modeled unsafe share (thermal model)")
    ax.set_ylabel("Screen prediction (weather-file count)")
    ax.legend(loc="upper left", fontsize=7.5)
    ax.text(0.97, 0.04, f"Spearman {s['holdout_all']['spearman']:.2f} on {s['holdout_all']['n']} unseen station-years",
            transform=ax.transAxes, ha="right", fontsize=7.5, color=INK2)
    ax.set_title("The screen ranks unseen stations;\nthe wind source sets the level", loc="left", fontsize=10, color=INK)
    save(fig, "fig11_screen_holdout", d)


def fig7_feeder():
    p = RES / "feeder_aging.json"
    if not p.exists():
        return
    h = json.loads(p.read_text())
    d = pd.DataFrame(h["groups"])
    order = d[d.scenario == "gas_ac"].sort_values("p_star").climate.tolist()
    labels = {"gas_ac": "Gas heat, central AC", "heat_pump": "Heat pump", "heat_pump_ev": "Heat pump and EV"}
    fig, ax = plt.subplots(figsize=(6.2, 3.6))
    for j, (sc, lab) in enumerate(labels.items()):
        q = d[d.scenario == sc].set_index("climate").loc[order]
        ax.scatter(q.p_star, np.arange(len(order)) + (j - 1) * 0.18, color=SLOT[j], s=30, label=lab, zorder=2)
    ax.axvline(1.0, color=INK2, lw=1, ls="--")
    ax.text(1.02, len(order) - 0.6, "peak at nameplate", fontsize=7.5, color=INK2, va="top")
    ax.set_yticks(range(len(order)), [NICE[c] for c in order], fontsize=8)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Annual peak (x nameplate) at which insulation ages at the normal rate")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=3, fontsize=7.5)
    ax.set_title("The same percent-of-nameplate peak means very different aging", loc="left", fontsize=10, color=INK)
    save(fig, "fig5_feeder_equal_life_peak", d)


def fig8_buildings():
    p = RES / "building_aging.csv"
    if not p.exists():
        return
    d = pd.read_csv(p)
    og = pd.read_csv(RES / "building_aging_ochre_transfer.csv")
    h = json.loads((RES / "building_aging.json").read_text())
    fig, ax = plt.subplots(figsize=(5.6, 4.2))
    ax.scatter(d.load_factor, d.p_star, s=7, color=SLOT[0], alpha=0.45, lw=0, label=f"Measured building-years ({len(d):,})")
    ax.scatter(og.load_factor, og.p_star_hourly, s=34, color=SLOT[1], edgecolor="white", lw=0.8,
               label="Simulated home groups (OCHRE, hourly)", zorder=3)
    ax.axhline(1.0, color=INK2, lw=1, ls="--")
    ax.text(0.99, 1.03, "peak at nameplate", transform=ax.get_yaxis_transform(), ha="right", fontsize=7.5, color=INK2)
    ax.set_xlabel("Load factor (mean load / annual peak)")
    ax.set_ylabel("Annual peak (x nameplate) at normal aging rate")
    ax.set_ylim(0.9, max(3.2, float(d.p_star.max()) + 0.1))
    ax.legend(loc="upper right", fontsize=7.5)
    ax.text(0.02, 0.12, f"Leave-one-site-out screen: R-squared {h['loso_r2_log']:.2f} (log)",
            transform=ax.transAxes, fontsize=7.5, color=INK2)
    ax.set_title("Load shape, not climate, sets how hard\na transformer can be peaked", loc="left", fontsize=10, color=INK)
    save(fig, "fig6_building_equal_life_peak", d[["building_id", "year", "site", "use", "load_factor", "ambient_top10_c",
                                                  "longest_run_80_h", "p_star"]])


def fig9_shared():
    p = RES / "building_groups.json"
    if not p.exists():
        return
    h = json.loads(p.read_text())
    ks = [str(k) for k in h["ks"]]
    rows = [{"buildings": int(k), "coincidence_factor": h["equal_peak"][k]["cf"]["median"],
             "shared_over_separate": h["equal_peak"][k]["saving"]["median"],
             "shared_p25": h["equal_peak"][k]["saving"]["p25"], "shared_p75": h["equal_peak"][k]["saving"]["p75"],
             "groups": h["equal_peak"][k]["n_groups"], "sites": h["equal_peak"][k]["n_sites"]} for k in ks]
    d = pd.DataFrame(rows)
    fig, ax = plt.subplots(figsize=(5.6, 3.9))
    x = np.log2(d.buildings)
    ax.fill_between(x, d.shared_p25, d.shared_p75, color=SLOT[0], alpha=0.15, lw=0)
    ax.plot(x, d.coincidence_factor, color=SLOT[1], lw=2, ls="--", marker="o", ms=5)
    ax.plot(x, d.shared_over_separate, color=SLOT[0], lw=2, marker="o", ms=5)
    ax.axhline(1.0, color=INK2, lw=1)
    ax.text(x.iloc[0], 1.006, "no saving: one transformer per building", fontsize=7.5, color=INK2, va="bottom")
    end = x.iloc[-1] + 0.12
    ax.text(end, d.coincidence_factor.iloc[-1], "Coincidence factor alone\n(what diversity promises)",
            fontsize=7.5, color=INK, va="center")
    ax.text(end, d.shared_over_separate.iloc[-1], "Shared transformer at\nnormal aging (actual;\nshaded: middle half)", fontsize=7.5,
            color=INK, va="center")
    k8 = d.set_index("buildings").loc[8]
    give = h["giveback_share_of_coincidence_saving"]["8"]
    ax.annotate("", xy=(3, k8.shared_over_separate - 0.004), xytext=(3, k8.coincidence_factor + 0.004),
                arrowprops={"arrowstyle": "<->", "color": INK2, "lw": 1})
    ax.text(3.1, k8.coincidence_factor + 0.024, f"gives back {give:.0%} of the\npromised saving (median)",
            fontsize=7.5, color=INK2, va="center")
    ax.set_xticks(x, [str(b) for b in d.buildings])
    ax.set_xlim(x.iloc[0] - 0.2, x.iloc[-1] + 1.55)
    ax.set_ylim(0.7, 1.04)
    ax.set_xlabel("Measured buildings sharing one transformer")
    ax.set_ylabel("Nameplate needed / sum of separate nameplates")
    ax.set_title("Sharing a transformer saves less than\nthe coincidence factor says", loc="left", fontsize=10, color=INK)
    save(fig, "fig7_shared_transformer", d)


def fig10_limits():
    if not (RES / "limits.json").exists():
        return
    b = pd.read_csv(RES / "limits_buildings.csv")
    h = pd.read_csv(RES / "limits_homes.csv")
    sets = [("p_star", None, "Aging only"),
            ("p_bind_a_distribution", "a_distribution", "Distribution limits\n(top oil 120 \u00b0C,\nhot spot 200 \u00b0C)"),
            ("p_bind_b_hot_spot_140", "b_hot_spot_140", "Hot spot\n140 \u00b0C"),
            ("p_bind_c_hot_spot_120", "c_hot_spot_120", "Hot spot\n120 \u00b0C")]
    rows = []
    for who, d in (("Measured building-years", b), ("Simulated home groups", h)):
        for col, scen, label in sets:
            share = float((d[f"binder_{scen}"] != "aging").mean()) if scen else 0.0
            rows.append({"series": who, "limit_set": label.replace("\n", " "), "n": len(d),
                         "p5": d[col].quantile(0.05), "median": d[col].median(), "p95": d[col].quantile(0.95),
                         "share_temperature_binds": share})
    t = pd.DataFrame(rows)
    fig, ax = plt.subplots(figsize=(6.4, 4.0))
    x = np.arange(len(sets))
    for i, (who, color, dx) in enumerate((("Measured building-years", SLOT[0], -0.13), ("Simulated home groups", SLOT[1], 0.13))):
        g = t[t.series == who]
        ax.vlines(x + dx, g.p5, g.p95, color=color, lw=2)
        ax.plot(x + dx, g["median"], "o", color=color, ms=7, mec="white", mew=1.5, label=f"{who} (n = {g.n.iloc[0]:,})")
        for j in range(1, len(sets)):
            ax.text(x[j] + dx, g.p95.iloc[j] + 0.05, f"{g.share_temperature_binds.iloc[j]:.0%}", ha="center",
                    fontsize=7.5, color=INK)
    ax.axhline(1.0, color=INK2, lw=1)
    ax.set_xticks(x, [s_[2] for s_ in sets], fontsize=8)
    ax.set_ylim(0.9, 3.25)
    ax.set_ylabel("Tolerable annual peak (x nameplate)")
    ax.legend(frameon=False, fontsize=8, loc="upper right")
    ax.text(0.99, 0.79, "Labels: share where temperature,\nnot aging, sets the peak", transform=ax.transAxes,
            ha="right", va="top", fontsize=7.5, color=INK2)
    ax.set_title("A temperature limit cuts the tolerable peak most\nwhere aging is most lenient (median, 5th to 95th)",
                 loc="left", fontsize=10, color=INK)
    save(fig, "fig8_limits", t)


def fig11_sag():
    if not (RES / "sag.json").exists():
        return
    from dataclasses import replace as _replace
    from ratinggap.sag import DRAKE_SPAN
    h = json.loads((RES / "sag.json").read_text())
    t_w = h["worst_clean_hour"]["temp_c"]
    temps = np.arange(15.0, 150.01, 0.5)
    rows, fig = [], None
    fig, ax = plt.subplots(figsize=(6.0, 4.0))
    ax.axvspan(75.0, t_w, color=INK2, alpha=0.10, lw=0)
    ax.text((75.0 + t_w) / 2, 6.05, "overheated hours\nin this repo", ha="center", va="bottom", fontsize=7.5, color=INK2)
    d75 = h["span"]["sag_at_75c_m"]
    ax.axhline(d75, color=INK2, lw=1, ls=":")
    ax.text(166, d75 + 0.05, f"design sag at 75 \u00b0C,\nas strung ({d75:.2f} m)", fontsize=7.5, color=INK2,
            va="bottom", ha="right")
    for color, (label, c) in zip(SLOT, (("No creep", 0.0), ("Creep = 15 \u00b0C", 15.0), ("Creep = 25 \u00b0C", 25.0))):
        sp = _replace(DRAKE_SPAN, creep_equiv_c=c)
        sag = sp.sag_m(temps)
        ax.plot(temps, sag, color=color, lw=2, label=label)
        kp = sp.knee_point_c()
        ax.plot([kp], sp.sag_m(kp), "o", color=color, ms=7, mec="white", mew=1.5)
        rows += [{"creep_equiv_c": c, "temp_c": float(t), "sag_m": float(v)} for t, v in zip(temps, sag)]
    ax.legend(frameon=False, fontsize=8, loc="lower right", bbox_to_anchor=(1.0, 0.02))
    ax.text(0.02, 0.97, "Dots: knee point. Above it the steel core carries the span,\nsag grows more slowly and the creep curves merge",
            transform=ax.transAxes, fontsize=7.5, color=INK2, va="top")
    ax.set_xlim(15, 167)
    ax.set_ylim(6.0, 11.6)
    ax.set_xlabel("Conductor temperature (\u00b0C)")
    ax.set_ylabel("Sag, 300 m Drake span (m)")
    ax.set_title(f"The worst overheated hour ({t_w:.1f} \u00b0C) sags {h['worst_hour_extra_sag_m']['main']:.2f} m "
                 "past design;\ncreep raises the curve and pulls the knee in", loc="left", fontsize=10, color=INK)
    save(fig, "fig9_sag", pd.DataFrame(rows))


if __name__ == "__main__":
    for f in (fig1_static_bracket, fig2_aar_vs_static, fig3_peak_headroom, fig4_transformer_duration,
              fig5_generators, fig6_screen, fig7_feeder, fig8_buildings, fig9_shared, fig10_limits, fig11_sag):
        f()
        print(f.__name__)
