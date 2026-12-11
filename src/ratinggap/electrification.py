"""Track 9: new EV and heat pump load on a service transformer, over a full year.

saturationpoint (github.com/ASM-21/saturationpoint, track R.2) restated its
service-transformer limit from nameplate to the IEEE C57.91 normal-life
criterion and found that it more than triples the EV adoption a median feeder
takes (22.5% to 78.7%). It checked that limit on two design days per station,
the coldest and the hottest, each repeated to a daily steady state. This track
asks the question ratinggap is built for: is that design-day check a safe
stand-in for a full year of real weather, and does new load use up thermal
margin in proportion to the kVA it adds?

One service transformer serves N homes (gas-heated, with central air). Homes
adopt an EV, a heat pump, or both, one at a time in random order. For each
adoption level the full typical year is run through the Track 7 thermal model
(5-minute steps), and four limits are checked:

* nameplate      the hourly load never exceeds 1.0 per unit of kVA;
* full year      the hottest spot never exceeds 120 C and no day ages the
                 insulation faster than a normal day (daily F_EQA <= 1): the
                 saturationpoint normal-life criterion applied to all 365 days;
* design days    the same criterion on the coldest and hottest days only, each
                 repeated to steady state (saturationpoint's method);
* annual aging   the year's mean F_AA <= 1 and hot spot <= 120 C (the looser
                 annual reading of "normal life").

Everything here is synthetic and labelled as such. The weather is measured
(typical meteorological year); the homes, cars and heat pumps are models whose
parameters are stated below and varied in falsify_electrification(). No
utility load data, metering or feeder model is used.

EV model: one Level 2 charger per adopting home, one session on most days,
arrival in the evening, energy drawn from a lognormal around a daily need that
rises in the cold (range loss and cabin heat). Strategies: unmanaged (charge on
arrival), a single-boundary time-of-use timer (everyone starts at midnight,
the off-peak start in the EV Project data), and staggered starts (each home
assigned one of four start hours from midnight).

Heat pump model: heat demand UA * (balance - T) per home, supplied by an
air-source heat pump with the Staffell et al. (2012) ASHP COP regression,
sized to the station's 99th percentile heating hour and derated as it gets
colder; any shortfall is met by resistance backup at COP 1. Cooling is
unchanged: the gas-heated home already had central air.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

from .transformer import TransformerParams, simulate, synthetic_load


@dataclass(frozen=True)
class HomeParams:
    n_homes: int = 10
    annual_kwh: float = 10_500.0  # per home, roughly the US residential average (assumed)
    power_factor: float = 0.95
    base_loading: float = 0.80  # base annual peak / nameplate: how the transformer was sized


@dataclass(frozen=True)
class EVParams:
    charger_kw: float = 7.2  # Level 2, 30 A at 240 V
    daily_kwh: float = 9.0  # ~30 miles a day at 0.30 kWh/mile (assumed)
    energy_sigma: float = 0.6  # lognormal spread of a session's energy
    plug_in_prob: float = 0.85  # share of days with a home session
    arrival_mean_h: float = 18.5
    arrival_sd_h: float = 1.75
    cold_per_c: float = 0.02  # extra energy per C of daily mean below cold_ref_c
    cold_ref_c: float = 10.0
    timer_start_h: int = 24  # midnight, as hours after the arrival day's 00:00
    stagger_hours: tuple = (0, 1, 2, 3)


@dataclass(frozen=True)
class HPParams:
    ua_kw_per_k: float = 0.30  # median home heat loss, thermal kW per K (assumed)
    ua_sigma: float = 0.30  # lognormal spread across homes
    balance_c: float = 15.5
    balance_spread_c: float = 1.5  # uniform +/- across homes
    sink_c: float = 40.0  # supply temperature in the Staffell ASHP regression
    design_quantile: float = 0.01  # sized at the station's 1% coldest hour
    sizing_ratio: float = 1.0  # capacity at design temperature / design heat loss
    derate_per_c: float = 0.02  # capacity change per C away from the design temperature
    min_cop: float = 1.0


STRATEGIES = ("unmanaged", "timer", "staggered")
SCENARIOS = ("ev_unmanaged", "ev_timer", "ev_staggered", "hp", "ev_hp")
CRITERIA = ("nameplate", "full_year", "design_days", "design_days_stacked", "annual_aging", "gassing_140")


def base_load_kw(wx: pd.DataFrame, hp: HomeParams = HomeParams()) -> np.ndarray:
    """Aggregate base kW of the N homes: Track 7's weather-driven shape, scaled to annual energy."""
    shape = synthetic_load(wx)
    return shape / shape.sum() * hp.annual_kwh * hp.n_homes


def staffell_cop(t_air_c, sink_c: float = 40.0, min_cop: float = 1.0) -> np.ndarray:
    """ASHP COP regression of Staffell et al. (2012): 6.08 - 0.09 dT + 0.0005 dT^2."""
    dt = np.maximum(sink_c - np.asarray(t_air_c, dtype=float), 15.0)
    return np.maximum(6.08 - 0.09 * dt + 0.0005 * dt**2, min_cop)


def hp_profiles(wx: pd.DataFrame, n: int, p: HPParams, rng: np.random.Generator) -> np.ndarray:
    """Added electric kW per home if it switches from gas to a heat pump, shape (hours, n)."""
    t = wx["t_air_c"].to_numpy()[:, None]
    ua = p.ua_kw_per_k * np.exp(rng.normal(0.0, p.ua_sigma, n))[None, :]
    bal = p.balance_c + rng.uniform(-p.balance_spread_c, p.balance_spread_c, n)[None, :]
    demand = ua * np.maximum(bal - t, 0.0)  # thermal kW
    t_design = float(np.quantile(wx["t_air_c"], p.design_quantile))
    cap_design = p.sizing_ratio * ua * np.maximum(bal - t_design, 0.0)
    cap = cap_design * np.clip(1.0 + p.derate_per_c * (t - t_design), 0.3, 1.6)
    from_hp = np.minimum(demand, cap)
    backup = demand - from_hp
    return from_hp / staffell_cop(t, p.sink_c, p.min_cop) + backup


def ev_sessions(wx: pd.DataFrame, n: int, p: EVParams, rng: np.random.Generator):
    """Per home and day: arrival hour (float, hours after that day's 00:00) and energy kWh."""
    days = len(wx) // 24
    daily_mean = wx.groupby("day")["t_air_c"].mean().to_numpy()[:days]
    cold = 1.0 + p.cold_per_c * np.maximum(p.cold_ref_c - daily_mean, 0.0)
    plug = rng.random((days, n)) < p.plug_in_prob
    mu = np.log(p.daily_kwh / p.plug_in_prob) - 0.5 * p.energy_sigma**2  # mean need preserved
    energy = np.exp(rng.normal(mu, p.energy_sigma, (days, n))) * cold[:, None] * plug
    arrival = np.clip(rng.normal(p.arrival_mean_h, p.arrival_sd_h, (days, n)), 14.0, 23.75)
    return arrival, energy


def _place(start_h: np.ndarray, energy: np.ndarray, power_kw: float, hours: int) -> np.ndarray:
    """Hourly kW of constant-power sessions starting at fractional hours; wraps at year end."""
    days, n = energy.shape
    out = np.zeros((hours, n))
    dur = energy / power_kw
    t0 = (np.arange(days)[:, None] * 24.0 + start_h)
    t1 = t0 + dur
    max_span = int(np.ceil(dur.max())) + 2 if energy.size else 1
    for k in range(max_span):
        h = np.floor(t0) + k  # hour bin
        overlap = np.clip(np.minimum(t1, h + 1) - np.maximum(t0, h), 0.0, 1.0)
        idx = (h.astype(int) % hours)
        for j in range(n):
            np.add.at(out[:, j], idx[:, j], overlap[:, j] * power_kw)
    return out


def ev_profiles(wx: pd.DataFrame, n: int, p: EVParams, rng: np.random.Generator) -> dict:
    """kW per home if it owns an EV, for each charging strategy, shape (hours, n).

    The same sessions (arrival, energy) feed every strategy, so strategies differ
    only in when charging starts.
    """
    hours = len(wx)
    arrival, energy = ev_sessions(wx, n, p, rng)
    timer = np.maximum(arrival, float(p.timer_start_h))
    group = rng.integers(0, len(p.stagger_hours), n)
    stag = np.maximum(arrival, p.timer_start_h + np.asarray(p.stagger_hours, dtype=float)[group][None, :])
    return {"unmanaged": _place(arrival, energy, p.charger_kw, hours),
            "timer": _place(timer, energy, p.charger_kw, hours),
            "staggered": _place(stag, energy, p.charger_kw, hours),
            "group": group}


def stacked_design_day_ev(wx: pd.DataFrame, day: int, strategy: str, group: np.ndarray,
                          p: EVParams = EVParams(), quantile_z: float = 1.2816) -> np.ndarray:
    """A deliberately stacked design-day charging profile, shape (24, n), wrapped at midnight.

    Every EV arrives at the mean arrival time and needs the 90th percentile session
    energy for that day's temperature; the timer and staggered strategies start at
    their boundary. This is the 'what would fix the design-day check' variant.
    """
    n = len(group)
    t_mean = float(wx["t_air_c"].to_numpy()[day * 24:day * 24 + 24].mean())
    cold = 1.0 + p.cold_per_c * max(p.cold_ref_c - t_mean, 0.0)
    mu = np.log(p.daily_kwh / p.plug_in_prob) - 0.5 * p.energy_sigma**2
    energy = np.full((1, n), np.exp(mu + quantile_z * p.energy_sigma) * cold)
    start = np.full((1, n), p.arrival_mean_h)
    if strategy == "timer":
        start = np.maximum(start, float(p.timer_start_h))
    elif strategy == "staggered":
        start = np.maximum(start, p.timer_start_h + np.asarray(p.stagger_hours, dtype=float)[group][None, :])
    return _place(start, energy, p.charger_kw, 24)


def design_days(wx: pd.DataFrame) -> dict:
    """saturationpoint-style design days: the coldest and hottest daily mean in the typical year."""
    dm = wx.groupby("day")["t_air_c"].mean()
    return {"winter": int(dm.idxmin()), "summer": int(dm.idxmax())}


def _repeat_check(day_load_pu, day_amb, p: TransformerParams, repeats: int = 4):
    _, mx, f = simulate(np.tile(day_load_pu, (repeats, 1)), np.tile(day_amb, repeats), p)
    return f[-24:].mean(axis=0), mx[-24:].max(axis=0)


def evaluate_levels(load_pu: np.ndarray, amb: np.ndarray, dd: dict, p: TransformerParams,
                    stacked: dict | None = None) -> dict:
    """Per adoption level (columns): every limit, plus where the year's hottest spot falls."""
    _, mx, f = simulate(load_pu, amb, p)
    days = len(amb) // 24
    f_day = f[: days * 24].reshape(days, 24, -1).mean(axis=1)
    hs_day = mx[: days * 24].reshape(days, 24, -1).max(axis=1)
    worst_day_faa = f_day.max(axis=0)
    max_hs = mx.max(axis=0)
    dd_ok = np.ones(load_pu.shape[1], dtype=bool)
    dd_detail = {}
    for name, day in dd.items():
        sl = slice(day * 24, day * 24 + 24)
        fe, hs = _repeat_check(load_pu[sl], amb[sl], p)
        dd_ok &= (fe <= 1.0) & (hs <= 120.0)
        dd_detail[name] = (fe, hs)
    st_ok = np.ones(load_pu.shape[1], dtype=bool)
    for name, day in dd.items():
        if stacked is None:
            break
        fe, hs = _repeat_check(stacked[name], amb[day * 24:day * 24 + 24], p)
        st_ok &= (fe <= 1.0) & (hs <= 120.0)
    # The day that sets the full-year limit: the worse of aging and hot spot, scaled to its limit.
    # Margin to each limit in kelvin: the constant hot spot that would age as fast as the day
    # (110 C ages at the normal rate) against 110 C, and the day's peak hot spot against 120 C.
    theta_eq = 15000.0 / (15000.0 / 383.0 - np.log(np.maximum(f_day, 1e-300))) - 273.0
    severity = np.maximum(theta_eq - 110.0, hs_day - 120.0)
    binding_day = severity.argmax(axis=0)
    return {
        "nameplate": load_pu.max(axis=0) <= 1.0,
        "full_year": (worst_day_faa <= 1.0) & (max_hs <= 120.0),
        "design_days": dd_ok,
        "design_days_stacked": st_ok if stacked is not None else dd_ok,
        "annual_aging": (f.mean(axis=0) <= 1.0) & (max_hs <= 120.0),
        "gassing_140": max_hs <= 140.0,
        "peak_pu": load_pu.max(axis=0),
        "max_hot_spot": max_hs,
        "worst_day_faa": worst_day_faa,
        "annual_faa": f.mean(axis=0),
        "binding_day": binding_day,
        "hot_spot_hour": mx.argmax(axis=0),
        "dd_detail": dd_detail,
    }


def homes_that_fit(ok: np.ndarray) -> int:
    """Adopting homes before the first adoption level that fails (ok[0] is zero adoption)."""
    bad = np.flatnonzero(~ok)
    return int(bad[0] - 1) if bad.size else len(ok) - 1


def _season(month: int) -> str:
    return "winter" if month in (11, 12, 1, 2, 3) else "summer" if month in (6, 7, 8, 9) else "shoulder"


def run_station(wx: pd.DataFrame, draws: int = 20, seed: int = 9, homes: HomeParams = HomeParams(),
                ev: EVParams = EVParams(), hpp: HPParams = HPParams(),
                p: TransformerParams = TransformerParams()) -> dict:
    """All scenarios at one station; returns per-draw rows and medians."""
    n = homes.n_homes
    base = base_load_kw(wx, homes)
    kva = base.max() / homes.power_factor / homes.base_loading
    amb = wx["t_air_c"].to_numpy()
    dd = design_days(wx)
    months = wx["month"].to_numpy()
    rows = []
    for d in range(draws):
        rng = np.random.default_rng([seed, d])
        evp = ev_profiles(wx, n, ev, rng)
        hpk = hp_profiles(wx, n, hpp, rng)
        order = rng.permutation(n)
        added = {"ev_unmanaged": evp["unmanaged"], "ev_timer": evp["timer"],
                 "ev_staggered": evp["staggered"], "hp": hpk, "ev_hp": evp["unmanaged"] + hpk}
        strat = {"ev_unmanaged": "unmanaged", "ev_timer": "timer", "ev_staggered": "staggered",
                 "ev_hp": "unmanaged"}
        for scen, per_home in added.items():
            cum = np.concatenate([np.zeros((len(base), 1)), np.cumsum(per_home[:, order], axis=1)], axis=1)
            load_pu = (base[:, None] + cum) / homes.power_factor / kva
            stacked = {}
            for name, day in dd.items():
                sl = slice(day * 24, day * 24 + 24)
                day_add = np.zeros((24, n))
                if scen in strat:
                    day_add += stacked_design_day_ev(wx, day, strat[scen], evp["group"], ev)
                if scen in ("hp", "ev_hp"):
                    day_add += hpk[sl]
                day_cum = np.concatenate([np.zeros((24, 1)), np.cumsum(day_add[:, order], axis=1)], axis=1)
                stacked[name] = (base[sl, None] + day_cum) / homes.power_factor / kva
            ev_ = evaluate_levels(load_pu, amb, dd, p, stacked)
            row = {"station": wx.attrs["station"].key, "draw": d, "scenario": scen}
            for c in CRITERIA:
                row[f"fit_{c}"] = homes_that_fit(ev_[c])
            k_fail = row["fit_full_year"] + 1
            if k_fail <= n:
                h = int(ev_["hot_spot_hour"][k_fail])
                bday = int(ev_["binding_day"][k_fail])
                row.update({
                    "bind_peak_pu": float(ev_["peak_pu"][k_fail]),
                    "bind_day": bday,
                    "bind_season": _season(int(months[bday * 24 + 12])),
                    "bind_day_is_design_day": bday in dd.values(),
                    "bind_day_mean_c": float(amb[bday * 24:bday * 24 + 24].mean()),
                    "bind_by_aging": bool(ev_["worst_day_faa"][k_fail] > 1.0),
                    "hot_spot_hour_c": float(amb[h]),
                })
            row["added_peak_kw_all_homes"] = float((base + per_home.sum(axis=1)).max() - base.max())
            row["annual_faa_all_homes"] = float(ev_["annual_faa"][-1])
            row["annual_faa_none"] = float(ev_["annual_faa"][0])
            rows.append(row)
    return {"rows": rows, "kva": float(kva), "base_peak_kw": float(base.max()),
            "design_days": dd, "design_day_mean_c": {k: float(amb[v * 24:v * 24 + 24].mean()) for k, v in dd.items()}}


def summarize_station(res: dict, n: int) -> dict:
    df = pd.DataFrame(res["rows"])
    out = {"kva": res["kva"], "base_peak_kw": res["base_peak_kw"],
           "design_day_mean_c": res["design_day_mean_c"], "scenarios": {}}
    for scen, g in df.groupby("scenario"):
        s = {f"share_{c}": float(g[f"fit_{c}"].median() / n) for c in CRITERIA}
        s["design_days_overstate_share"] = float((g["fit_design_days"] > g["fit_full_year"]).mean())
        s["design_days_understate_share"] = float((g["fit_design_days"] < g["fit_full_year"]).mean())
        s["design_days_overstate_median_homes"] = float((g["fit_design_days"] - g["fit_full_year"]).median())
        s["stacked_overstate_share"] = float((g["fit_design_days_stacked"] > g["fit_full_year"]).mean())
        s["stacked_understate_median_homes"] = float((g["fit_full_year"] - g["fit_design_days_stacked"]).median())
        s["thermal_over_nameplate_share"] = float((g["fit_full_year"] > g["fit_nameplate"]).mean())
        bound = g.dropna(subset=["bind_peak_pu"]) if "bind_peak_pu" in g else g.iloc[0:0]
        s["full_year_binds_share"] = float(len(bound) / len(g))
        if len(bound):
            s["bind_peak_pu_median"] = float(bound["bind_peak_pu"].median())
            s["bind_winter_share"] = float((bound["bind_season"] == "winter").mean())
            s["bind_on_design_day_share"] = float(bound["bind_day_is_design_day"].astype(bool).mean())
            s["bind_by_aging_share"] = float(bound["bind_by_aging"].astype(bool).mean())
            s["bind_day_mean_c_median"] = float(bound["bind_day_mean_c"].median())
        s["annual_faa_all_homes_median"] = float(g["annual_faa_all_homes"].median())
        s["added_peak_kw_all_homes_median"] = float(g["added_peak_kw_all_homes"].median())
        out["scenarios"][scen] = s
    out["annual_faa_no_adoption"] = float(df["annual_faa_none"].median())
    return out


def electrification_track(stations: dict, draws: int = 20, **kw) -> dict:
    n = kw.get("homes", HomeParams()).n_homes
    out = {"params": {"homes": HomeParams().__dict__, "ev": {k: v for k, v in EVParams().__dict__.items()},
                      "hp": HPParams().__dict__, "draws": draws}, "stations": {}}
    for key, wx in stations.items():
        out["stations"][key] = summarize_station(run_station(wx, draws=draws, **kw), n)
    return out


__all__ = ["EVParams", "HPParams", "HomeParams", "electrification_track", "replace", "run_station"]


# --- Track 9 falsification -------------------------------------------------------------------
#
# Claims (E = electrification), each tested at every station in every scenario:
#
# * E1  the full-year C57.91 limit admits at least as many homes as nameplate, in every
#       scenario of new load (nameplate is conservative);
# * E2  the two-design-day check overstates how many unmanaged-EV homes fit, by at least one
#       home at the median;
# * E3  for heat pumps alone, the two-design-day check lands within one home of the full year
#       at the median;
# * E4  a design-day check with deliberately stacked charging does not overstate unmanaged EV
#       capacity in more than 10% of draws;
# * E5  a single-boundary midnight timer ages the transformer faster than unmanaged charging
#       once every home has an EV.

FALSIFY_SCENARIOS = {
    "baseline": {},
    "transformer sized for 0.6 of base peak": {"homes": {"base_loading": 0.6}},
    "transformer sized for 1.0 of base peak": {"homes": {"base_loading": 1.0}},
    "6 homes per transformer": {"homes": {"n_homes": 6}},
    "15 homes per transformer": {"homes": {"n_homes": 15}},
    "11.5 kW chargers": {"ev": {"charger_kw": 11.5}},
    "6 kWh a day of driving": {"ev": {"daily_kwh": 6.0}},
    "13 kWh a day of driving": {"ev": {"daily_kwh": 13.0}},
    "arrivals spread 3 h": {"ev": {"arrival_sd_h": 3.0}},
    "no cold-weather EV penalty": {"ev": {"cold_per_c": 0.0}},
    "heat pump sized to 0.8 of design load": {"hp": {"sizing_ratio": 0.8}},
    "heat pump at a 50 C supply (lower COP)": {"hp": {"sink_c": 50.0}},
    "oil time constant 5 h": {"p": {"tau_to_h": 5.0}},
    "loss ratio 5 (saturationpoint's)": {"p": {"r_loss": 5.0}},
}


def _claims_for(stations_summary: dict) -> dict:
    out = {}
    for key, st in stations_summary.items():
        sc = st["scenarios"]
        out[key] = {
            "E1_nameplate_conservative": all(s["share_full_year"] >= s["share_nameplate"] for s in sc.values()),
            "E2_design_days_overstate_ev": sc["ev_unmanaged"]["design_days_overstate_median_homes"] >= 1.0,
            "E3_design_days_fit_hp": abs(sc["hp"]["design_days_overstate_median_homes"]) <= 1.0,
            "E4_stacked_check_safe": sc["ev_unmanaged"]["stacked_overstate_share"] <= 0.10,
            "E5_timer_ages_faster": (sc["ev_timer"]["annual_faa_all_homes_median"]
                                     > sc["ev_unmanaged"]["annual_faa_all_homes_median"]),
            "ev_unmanaged_full_year": sc["ev_unmanaged"]["share_full_year"],
            "ev_unmanaged_design_days": sc["ev_unmanaged"]["share_design_days"],
            "hp_full_year": sc["hp"]["share_full_year"],
        }
    return out


def falsify_electrification(stations: dict, draws: int = 10, baseline: dict | None = None) -> dict:
    """Rerun Track 9 under single changes to its assumptions; baseline reuses the main run."""
    out = {}
    for name, spec in FALSIFY_SCENARIOS.items():
        if name == "baseline" and baseline is not None:
            out[name] = _claims_for(baseline["stations"])
            continue
        kw = {"homes": replace(HomeParams(), **spec.get("homes", {})),
              "ev": replace(EVParams(), **spec.get("ev", {})),
              "hpp": replace(HPParams(), **spec.get("hp", {})),
              "p": replace(TransformerParams(), **spec.get("p", {}))}
        summ = {key: summarize_station(run_station(wx, draws=draws, **kw), kw["homes"].n_homes)
                for key, wx in stations.items()}
        out[name] = _claims_for(summ)
    verdict = {}
    for claim in ("E1_nameplate_conservative", "E2_design_days_overstate_ev", "E3_design_days_fit_hp",
                  "E4_stacked_check_safe", "E5_timer_ages_faster"):
        fails = [f"{s} @ {k}" for s, rows in out.items() for k, r in rows.items() if not r[claim]]
        verdict[claim] = {"holds_everywhere": not fails, "failures": fails, "n_failures": len(fails)}
    verdict["n_scenarios"] = len(out) - 1
    verdict["n_cases"] = sum(len(r) for r in out.values())
    return {"scenarios": out, "verdict": verdict}
