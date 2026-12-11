"""Track 6: thermal strain to sag. What an over-temperature hour does to clearance.

A rating's maximum operating temperature is really a sag limit: the span was
designed so that at that temperature the conductor still clears the ground and
crossings. This track turns a conductor temperature into sag with a bilinear
ACSR model:

* aluminium and steel share one zero-stress length at the reference
  temperature (no creep, no pre-stress difference);
* each layer strains thermally with its own expansion coefficient;
* aluminium cannot carry compression, so above the "knee point" the steel core
  alone carries the load and sag grows at the slower steel rate;
* span geometry is parabolic: sag D = w S^2 / (8 H), arc length L = S + 8 D^2 / (3 S).

The horizontal tension H at any temperature is found by bisection on the force
balance between geometric and material strain.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class ACSRSpan:
    name: str = "Drake 795 ACSR 26/7, 300 m level span"
    span_m: float = 300.0
    weight_n_m: float = 15.97
    area_al_m2: float = 402.8e-6
    area_st_m2: float = 65.4e-6
    e_al_pa: float = 55.0e9
    e_st_pa: float = 190.0e9
    alpha_al: float = 23.0e-6
    alpha_st: float = 11.5e-6
    rbs_n: float = 140.1e3
    t_ref_c: float = 15.0
    everyday_tension_frac: float = 0.20  # of rated breaking strength at t_ref
    al_creep_strain: float = 0.0  # permanent aluminium elongation (creep / settling), strain

    def _geom_length(self, h):
        d = self.weight_n_m * self.span_m**2 / (8.0 * h)
        return self.span_m + 8.0 * d**2 / (3.0 * self.span_m)

    def _force(self, strain, t_c):
        dt = t_c - self.t_ref_c
        s_al = np.maximum(self.e_al_pa * (strain - self.alpha_al * dt - self.al_creep_strain), 0.0)
        s_st = self.e_st_pa * (strain - self.alpha_st * dt)
        return self.area_al_m2 * s_al + self.area_st_m2 * s_st

    @property
    def zero_stress_length(self) -> float:
        h0 = self.everyday_tension_frac * self.rbs_n
        lo, hi = 0.0, 0.02
        for _ in range(80):  # strain at t_ref that carries h0 (force is monotone in strain)
            mid = 0.5 * (lo + hi)
            if self._force(mid, self.t_ref_c) < h0:
                lo = mid
            else:
                hi = mid
        return self._geom_length(h0) / (1.0 + 0.5 * (lo + hi))

    def tension(self, t_c, iters=80):
        t_c = np.asarray(t_c, dtype=float)
        l0 = self.zero_stress_length
        lo = np.full(t_c.shape, 1.0)
        hi = np.full(t_c.shape, self.rbs_n)
        for _ in range(iters):
            mid = 0.5 * (lo + hi)
            strain = self._geom_length(mid) / l0 - 1.0
            resid = self._force(strain, t_c) - mid  # decreasing in H
            lo = np.where(resid > 0, mid, lo)
            hi = np.where(resid > 0, hi, mid)
        return 0.5 * (lo + hi)

    def sag(self, t_c):
        return self.weight_n_m * self.span_m**2 / (8.0 * self.tension(t_c))

    def knee_point_c(self) -> float:
        """Temperature at which aluminium stress reaches zero."""
        ts = np.linspace(self.t_ref_c, 250.0, 2351)
        h = self.tension(ts)
        strain = self._geom_length(h) / self.zero_stress_length - 1.0
        s_al = strain - self.alpha_al * (ts - self.t_ref_c) - self.al_creep_strain
        idx = np.argmax(s_al <= 0)
        return float(ts[idx]) if s_al[idx] <= 0 else float("nan")
