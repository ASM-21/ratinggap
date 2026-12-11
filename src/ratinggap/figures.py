"""Figures for README and FINDINGS. Requires the optional ``figures`` extra (matplotlib)."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .heat_balance import DRAKE
from .ratings import Assumptions, rate_station

INK = "#1f2328"
MUTED = "#6e7781"
C = {"static": "#0969da", "seasonal": "#8250df", "aar": "#cf222e",
     "ambient": "#bf8700", "wind_speed": "#0969da", "wind_angle": "#54aeff", "solar": "#8c959f"}
LABEL = {"greensboro": "Greensboro, NC", "miami": "Miami, FL", "sandpoint": "Sand Point, AK"}


def _style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.tick_params(colors=MUTED, labelsize=9)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(MUTED)


def draw_all(stations: dict, res: dict, out: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out.mkdir(parents=True, exist_ok=True)

    # 1. Ratio of actual capability to each rating method.
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.4), sharey=True)
    bins = np.linspace(0.4, 3.2, 57)
    for ax, (key, wx) in zip(axes, stations.items()):
        fr = rate_station(wx, DRAKE, Assumptions()).frame
        for m in ("static", "aar"):
            ax.hist(fr["actual"] / fr[m], bins=bins, histtype="step", lw=1.6, color=C[m],
                    density=True, label={"static": "static rating", "aar": "ambient-adjusted (AAR)"}[m])
        ax.axvline(1.0, color=INK, lw=0.8, ls="--")
        ax.set_title(LABEL[key], fontsize=10, color=INK, loc="left")
        ax.set_xlabel("actual capability / rating", fontsize=9, color=MUTED)
        _style(ax)
    axes[0].set_ylabel("share of hours (density)", fontsize=9, color=MUTED)
    axes[0].legend(frameon=False, fontsize=8, loc="upper right")
    fig.suptitle("Left of the dashed line the rating is above what the wire can carry",
                 fontsize=10, color=INK, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(out / "ratio_by_method.png", dpi=150)
    plt.close(fig)

    # 2. Which assumption carries the shortfall (static and AAR).
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.0), sharey=True)
    factors = ("ambient", "wind_speed", "wind_angle", "solar")
    for ax, m in zip(axes, ("static", "aar")):
        left = np.zeros(3)
        keys = list(stations)
        for f in factors:
            v = np.array([res["lines"]["stations"][k][f"attribution_{m}"]["share_of_shortfall"][f] for k in keys])
            ax.barh([LABEL[k] for k in keys], v, left=left, color=C[f], label=f.replace("_", " "))
            left += v
        ax.set_xlim(0, 1)
        ax.set_title(f"{'Static' if m == 'static' else 'Ambient-adjusted'}: share of shortfall",
                     fontsize=10, color=INK, loc="left")
        _style(ax)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, frameon=False, fontsize=8, ncol=4, loc="lower center")
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    fig.savefig(out / "shortfall_attribution.png", dpi=150)
    plt.close(fig)

    # 3. When the AAR is too high (Greensboro): hour of day x month.
    fr = rate_station(stations["greensboro"], DRAKE, Assumptions()).frame
    bad = (fr["aar"] > fr["actual"]).astype(float)
    grid = fr.assign(bad=bad).pivot_table(index="hour", columns="month", values="bad", aggfunc="mean")
    fig, ax = plt.subplots(figsize=(6.4, 4.2))
    im = ax.imshow(grid.to_numpy(), aspect="auto", cmap="Reds", vmin=0, vmax=0.6, origin="lower")
    ax.set_xticks(range(12), ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"])
    ax.set_yticks(range(0, 24, 3))
    ax.set_xlabel("month", fontsize=9, color=MUTED)
    ax.set_ylabel("local hour", fontsize=9, color=MUTED)
    ax.set_title("Greensboro: share of hours the AAR is above actual capability",
                 fontsize=10, color=INK, loc="left")
    fig.colorbar(im, ax=ax, fraction=0.04)
    _style(ax)
    fig.tight_layout()
    fig.savefig(out / "aar_when.png", dpi=150)
    plt.close(fig)

    # 4. Transformer peak capability by criterion.
    fig, ax = plt.subplots(figsize=(7, 3.0))
    crit = [("hotspot_110_peak", "hot spot never above 110 C"),
            ("hotspot_120_peak", "hot spot never above 120 C"),
            ("hotspot_140_peak", "hot spot never above 140 C"),
            ("equal_aging_peak", "normal insulation aging")]
    keys = list(stations)
    w = 0.2
    for i, (k, lab) in enumerate(crit):
        v = [res["transformers"]["stations"][s][k] for s in keys]
        ax.bar(np.arange(3) + (i - 1.5) * w, v, w, label=lab,
               color=["#9a6700", "#bf8700", "#d4a72c", "#0969da"][i])
    ax.axhline(1.0, color=INK, lw=0.8, ls="--")
    ax.set_xticks(range(3), [LABEL[k] for k in keys])
    ax.set_ylabel("daily peak / nameplate", fontsize=9, color=MUTED)
    ax.legend(frameon=False, fontsize=8, ncol=2, loc="upper left")
    ax.set_ylim(0, 2.2)
    _style(ax)
    fig.tight_layout()
    fig.savefig(out / "transformer_peak.png", dpi=150)
    plt.close(fig)

    # 5. Track 9: homes that fit on one service transformer, by limit and by kind of new load.
    el = res.get("electrification")
    if el:
        scen = [("ev_unmanaged", "EV"), ("ev_timer", "EV\ntimer"), ("ev_staggered", "EV\nstaggered"),
                ("hp", "Heat\npump"), ("ev_hp", "EV +\nheat pump")]
        crit = [("nameplate", "Nameplate", MUTED, "s"), ("full_year", "C57.91, full year", INK, "o"),
                ("design_days", "C57.91, two design days", C["aar"], "^"),
                ("design_days_stacked", "Design days, stacked charging", C["static"], "v")]
        fig, axes = plt.subplots(1, 3, figsize=(11, 3.6), sharey=True)
        x = np.arange(len(scen))
        for ax, key in zip(axes, el["stations"]):
            sc = el["stations"][key]["scenarios"]
            for j, (c, lab, col, mk) in enumerate(crit):
                ax.plot(x + (j - 1.5) * 0.12, [100 * sc[s][f"share_{c}"] for s, _ in scen], mk,
                        color=col, ms=6, label=lab, ls="none")
            ax.set_xticks(x, [l for _, l in scen], fontsize=8)
            ax.set_title(LABEL[key], fontsize=10, color=INK)
            ax.set_ylim(-5, 105)
            _style(ax)
        axes[0].set_ylabel("Homes that fit (% of 10, median)", fontsize=9, color=INK)
        axes[0].legend(fontsize=7.5, frameon=False, loc="upper left")
        fig.tight_layout()
        fig.savefig(out / "electrification_fit.png", dpi=150)
        plt.close(fig)
