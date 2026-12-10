"""Track 5: first-principles seasonal capacity of thermal generators.

Every model here returns output relative to itself, so a winter/summer capacity ratio needs no
plant data beyond technology and site climate. Elevation cancels in the ratio and is ignored.

Gas turbine (open Brayton cycle, constant-speed single shaft):
  - axial compressor at fixed speed moves a fixed volume, so mass flow m ~ 1 / T1
  - firing temperature T3 held at its base-load limit
  - first turbine nozzle choked, so pressure ratio pi ~ 1 / T1 at fixed T3 (variant: fixed pi)
  - polytropic compressor and turbine efficiencies, constant cp per side, fuel mass included
Combined cycle: that gas turbine plus a heat-recovery steam cycle whose efficiency is a fixed
fraction of the Carnot efficiency between the log-mean heat-recovery temperature and the
condenser, sized so steam makes about a third of plant output at ISO conditions.
Steam (fossil, nuclear): output at fixed heat input scales with 1 - Tc / Tm (Carnot form),
Tm the mean temperature of heat addition.
Condenser temperature by cooling assumption:
  wet tower      wet bulb + 15 K (approach + range + terminal difference)
  dry (air)      dry bulb + 25 K
  once-through   max(seasonal mean air, 2 C) + 12 K (air as a stand-in for water temperature)
These are textbook simplifications (constant-property air standard analysis); real units add
inlet cooling, duct firing, cold-day firing limits, anti-icing bleed and generator limits, none
of which are modeled. The point is the size of the thermodynamic seasonal swing.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

K0 = 273.15
T_ISO = K0 + 15.0
CP_AIR, G_AIR = 1.005, 1.40
CP_GAS, G_GAS = 1.15, 1.333
LHV_KJ_KG = 50_000.0
T_STACK = K0 + 90.0
STEAM_SHARE_ISO = 1.0 / 3.0


@dataclass(frozen=True)
class GasTurbine:
    name: str
    pressure_ratio_iso: float
    firing_temp_k: float
    eta_poly_compressor: float = 0.90
    eta_poly_turbine: float = 0.88
    pressure_ratio_exponent: float = 1.0  # pi ~ (T_ISO / T1) ** exponent; 0 = fixed pressure ratio


FRAME = GasTurbine("heavy-duty frame", 15.0, K0 + 1300.0)
AERO = GasTurbine("aeroderivative", 30.0, K0 + 1350.0, 0.91, 0.89)
FRAME_FIXED_PI = GasTurbine("frame, fixed pressure ratio", 15.0, K0 + 1300.0, pressure_ratio_exponent=0.0)


def _gt_state(gt: GasTurbine, t1_k):
    t1 = np.asarray(t1_k, dtype=float)
    pi = gt.pressure_ratio_iso * (T_ISO / t1) ** gt.pressure_ratio_exponent
    t2 = t1 * pi ** ((G_AIR - 1) / (G_AIR * gt.eta_poly_compressor))
    w_c = CP_AIR * (t2 - t1)
    far = np.maximum(CP_GAS * (gt.firing_temp_k - t2) / (LHV_KJ_KG - CP_GAS * gt.firing_temp_k), 0.0)
    t4 = gt.firing_temp_k * pi ** (-gt.eta_poly_turbine * (G_GAS - 1) / G_GAS)
    w_t = CP_GAS * (gt.firing_temp_k - t4)
    m = T_ISO / t1  # relative air mass flow
    return m, far, w_c, w_t, t4


def gas_turbine_power(gt: GasTurbine, t1_k):
    """Shaft power relative to ISO (15 C)."""
    m, far, w_c, w_t, _ = _gt_state(gt, t1_k)
    m0, far0, wc0, wt0, _ = _gt_state(gt, T_ISO)
    return (m * ((1 + far) * w_t - w_c)) / (m0 * ((1 + far0) * wt0 - wc0))


def condenser_temp_k(cooling: str, dry_bulb_c, wet_bulb_c, season_mean_c):
    if cooling == "wet_tower":
        return K0 + np.asarray(wet_bulb_c, float) + 15.0
    if cooling == "dry":
        return K0 + np.asarray(dry_bulb_c, float) + 25.0
    if cooling == "once_through":
        return K0 + np.maximum(np.asarray(season_mean_c, float), 2.0) + 12.0
    raise ValueError(cooling)


def _log_mean(a, b):
    return (a - b) / np.log(a / b)


def _steam_carnot_fraction(gt: GasTurbine, tc_iso_k: float) -> float:
    """Fraction of Carnot that makes steam one third of combined-cycle output at ISO."""
    m, far, w_c, w_t, t4 = _gt_state(gt, T_ISO)
    p_gt = m * ((1 + far) * w_t - w_c)
    q = m * (1 + far) * CP_GAS * (t4 - T_STACK)
    carnot = 1 - tc_iso_k / _log_mean(t4, T_STACK)
    return float(STEAM_SHARE_ISO / (1 - STEAM_SHARE_ISO) * p_gt / (q * carnot))


def combined_cycle_power(gt: GasTurbine, t1_k, tc_k, tc_iso_k: float = K0 + 40.0):
    """Gas turbine plus heat-recovery steam cycle, relative to ISO with the ISO condenser temperature."""
    f = _steam_carnot_fraction(gt, tc_iso_k)

    def total(t1, tc):
        m, far, w_c, w_t, t4 = _gt_state(gt, t1)
        p_gt = m * ((1 + far) * w_t - w_c)
        q = m * (1 + far) * CP_GAS * np.maximum(t4 - T_STACK, 0.0)
        p_st = q * f * (1 - np.asarray(tc, float) / _log_mean(t4, T_STACK))
        return p_gt + p_st

    return total(np.asarray(t1_k, float), tc_k) / total(T_ISO, tc_iso_k)


def steam_power(tc_k, tm_k: float):
    """Steam-cycle output at fixed heat input, up to a constant."""
    return 1 - np.asarray(tc_k, float) / tm_k


TM_FOSSIL_K = 620.0
TM_NUCLEAR_K = 545.0
