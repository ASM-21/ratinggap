"""Thermal strain to sag: what an overheated hour does to a span's clearance.

A conductor's maximum operating temperature is in practice a clearance limit: the span is
strung so that at that temperature it still clears the ground and crossings. This module turns
a conductor temperature into sag for a level ACSR span with a two-material state-change model:

* aluminium and steel share one zero-stress length, fixed when the span is strung at the
  reference temperature and everyday tension;
* each material strains thermally at its own rate and elastically at its own modulus;
* aluminium cannot carry compression, so above the knee point the steel core alone carries
  the tension and sag grows at the slower steel rate;
* creep is a permanent aluminium elongation after stringing, entered as the aluminium's
  thermal strain over an equivalent temperature (the convention reported by Guo et al., 2021),
  so it slackens the aluminium, raises sag at every temperature and lowers the knee;
* geometry is parabolic (sag D = w S^2 / 8H, arc length S + 8 D^2 / 3S) and the horizontal
  tension stands in for the axial tension, which differs from it by under 0.5% at these
  sag-to-span ratios. Elastic only: no plastic yield, no tension-dependent creep history.

Horizontal tension at any temperature is found by bisection, since the force balance between
the geometric strain and the material strain is monotone in tension.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

IN2_M2 = 0.00064516
LBF_N = 4.4482216152605
G = 9.80665


@dataclass(frozen=True)
class ACSRSpan:
    span_m: float = 300.0
    weight_n_per_m: float = 1.627 * G
    area_al_m2: float = 0.6247 * IN2_M2
    area_st_m2: float = (0.7264 - 0.6247) * IN2_M2
    e_al_pa: float = 55.0e9
    e_st_pa: float = 190.0e9
    alpha_al: float = 23.0e-6
    alpha_st: float = 11.5e-6
    rbs_n: float = 31500.0 * LBF_N
    t_ref_c: float = 15.0
    everyday_frac: float = 0.20
    creep_equiv_c: float = 0.0
    source: str = (
        "Drake 795 kcmil 26/7 ACSR. Weight 1,627 kg/km and rated strength 31,500 lb: Southwire SPEC 80100. Aluminium "
        "and total areas 0.6247 and 0.7264 in2: Southwire Drake 26/7 table (same stranding, 0.1749 in aluminium and "
        "0.1360 in steel wires). Moduli 55 and 190 GPa (composite about 74 GPa): IEEE sag-tension tutorial, after CIGRE "
        "TB 324. Expansion coefficients 23.0 and 11.5 per million per deg C: handbook values; Guo et al. (2021) use 23 "
        "and 12. Everyday tension 20% of rated strength at 15 deg C and creep as an equivalent temperature: the cases "
        "Guo et al. (2021) analyse. Span 300 m level: an assumption, varied."
    )

    @property
    def ea_n(self) -> float:
        return self.e_al_pa * self.area_al_m2 + self.e_st_pa * self.area_st_m2

    @property
    def composite_alpha(self) -> float:
        return (self.e_al_pa * self.area_al_m2 * self.alpha_al + self.e_st_pa * self.area_st_m2 * self.alpha_st) / self.ea_n

    def _length(self, h):
        d = self.weight_n_per_m * self.span_m ** 2 / (8.0 * h)
        return self.span_m + 8.0 * d ** 2 / (3.0 * self.span_m)

    def _force(self, strain, t_c, knee: bool = True):
        dt = np.asarray(t_c, float) - self.t_ref_c
        creep = self.alpha_al * self.creep_equiv_c
        s_al = self.e_al_pa * (strain - self.alpha_al * dt - creep)
        if knee:
            s_al = np.maximum(s_al, 0.0)
        s_st = self.e_st_pa * (strain - self.alpha_st * dt)
        return self.area_al_m2 * s_al + self.area_st_m2 * s_st

    @property
    def everyday_tension_n(self) -> float:
        return self.everyday_frac * self.rbs_n

    @property
    def zero_stress_length_m(self) -> float:
        """Fixed at stringing: reference temperature, everyday tension, before any creep."""
        strung = replace(self, creep_equiv_c=0.0)
        h0 = self.everyday_tension_n
        lo, hi = 0.0, 0.02
        for _ in range(100):  # strain at the reference temperature that carries h0
            mid = 0.5 * (lo + hi)
            lo, hi = (mid, hi) if strung._force(mid, self.t_ref_c) < h0 else (lo, mid)
        return self._length(h0) / (1.0 + 0.5 * (lo + hi))

    def tension_n(self, t_c, knee: bool = True, iters: int = 100) -> np.ndarray:
        t = np.atleast_1d(np.asarray(t_c, float))
        l0 = self.zero_stress_length_m
        lo, hi = np.full(t.shape, 1.0), np.full(t.shape, self.rbs_n)
        for _ in range(iters):
            mid = 0.5 * (lo + hi)
            resid = self._force(self._length(mid) / l0 - 1.0, t, knee) - mid  # falls as tension rises
            lo, hi = np.where(resid > 0, mid, lo), np.where(resid > 0, hi, mid)
        return 0.5 * (lo + hi)

    def sag_m(self, t_c, knee: bool = True) -> np.ndarray:
        return self.weight_n_per_m * self.span_m ** 2 / (8.0 * self.tension_n(t_c, knee))

    def aluminium_stress_pa(self, t_c) -> np.ndarray:
        h = self.tension_n(t_c)
        strain = self._length(h) / self.zero_stress_length_m - 1.0
        dt = np.atleast_1d(np.asarray(t_c, float)) - self.t_ref_c
        return self.e_al_pa * (strain - self.alpha_al * dt - self.alpha_al * self.creep_equiv_c)

    def knee_point_c(self, hi_c: float = 400.0) -> float:
        """Temperature at which the aluminium stress reaches zero (nan if not reached by hi_c)."""
        lo, hi = self.t_ref_c - 60.0, hi_c
        if self.aluminium_stress_pa(hi)[0] > 0:
            return float("nan")
        for _ in range(60):
            mid = 0.5 * (lo + hi)
            lo, hi = (mid, hi) if self.aluminium_stress_pa(mid)[0] > 0 else (lo, mid)
        return 0.5 * (lo + hi)


DRAKE_SPAN = ACSRSpan()
