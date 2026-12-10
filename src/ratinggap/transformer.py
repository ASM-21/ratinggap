"""Track 2: distribution transformer hot-spot temperature and insulation aging.

IEEE C57.91 Clause 7 exponential model, as restated openly in Staszewski and Rebizant,
Energies 18(24):6469 (2025, CC BY 4.0). Per time step with load K (per unit of nameplate)
and ambient theta_A held constant over the step:

    ultimate top-oil rise    dTO_U = dTO_R * ((K^2 R + 1) / (R + 1))^n
    ultimate hot-spot grad.  dH_U  = dH_R * K^(2m)
    each rise relaxes toward its ultimate value with time constant tau_TO or tau_W
    hot spot                 theta_H = theta_A + dTO + dH
    aging acceleration       F_AA = exp(15000/383 - 15000/(theta_H + 273))   (110 deg C reference)

The standard's own text is paywalled and not reproduced here. Parameter values carry sources
or are labelled assumptions in DISTRIBUTION_65C.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class TransformerSpec:
    name: str
    top_oil_rise_rated_k: float
    hot_spot_gradient_rated_k: float
    loss_ratio_r: float  # load loss / no-load loss at rated load
    n: float  # top-oil exponent
    m: float  # winding exponent
    tau_oil_min: float
    tau_winding_min: float
    source: str


DISTRIBUTION_65C = TransformerSpec(
    name="ONAN distribution transformer, 65 C average winding rise, thermally upgraded paper",
    top_oil_rise_rated_k=55.0,
    hot_spot_gradient_rated_k=25.0,
    loss_ratio_r=5.0,
    n=0.8,
    m=0.8,
    tau_oil_min=180.0,
    tau_winding_min=4.0,
    source=(
        "Hot-spot rise 80 K at rated load (65 K average winding rise + 15 K) is the US rating basis giving 110 C at "
        "30 C ambient. ASSUMPTIONS: the 55/25 split, R = 5. n = m = 0.8 for ONAN per Staszewski and Rebizant (2025). "
        "Time constants 180 min oil and 4 min winding are Alliander transformer-thermal-model's distribution defaults "
        "(IEC 60076-7 based). Split, R and time constants are varied in sensitivity tests."
    ),
)


def aging_factor(hot_spot_c):
    """IEEE thermally upgraded paper aging acceleration factor (1.0 at 110 deg C)."""
    return np.exp(15000.0 / 383.0 - 15000.0 / (np.asarray(hot_spot_c, dtype=float) + 273.0))


def simulate(spec: TransformerSpec, load_pu, ambient_c, step_min: float, initial: str = "steady") -> pd.DataFrame:
    """March the Clause 7 model through a load and ambient series of equal-length steps."""
    k = np.asarray(load_pu, dtype=float)
    ta = np.asarray(ambient_c, dtype=float)
    r, n, m = spec.loss_ratio_r, spec.n, spec.m
    to_u = spec.top_oil_rise_rated_k * ((k ** 2 * r + 1) / (r + 1)) ** n
    h_u = spec.hot_spot_gradient_rated_k * k ** (2 * m)
    a_o = np.exp(-step_min / spec.tau_oil_min)
    a_w = np.exp(-step_min / spec.tau_winding_min)
    to = np.empty_like(k)
    h = np.empty_like(k)
    to_prev = to_u[0] if initial == "steady" else 0.0
    h_prev = h_u[0] if initial == "steady" else 0.0
    for i in range(len(k)):
        to_prev = to_u[i] + (to_prev - to_u[i]) * a_o
        h_prev = h_u[i] + (h_prev - h_u[i]) * a_w
        to[i], h[i] = to_prev, h_prev
    hs = ta + to + h
    return pd.DataFrame({"load_pu": k, "ambient_c": ta, "top_oil_c": ta + to, "hot_spot_c": hs, "faa": aging_factor(hs)})


def equivalent_aging(result: pd.DataFrame) -> float:
    """Mean aging acceleration over the period (1.0 = normal life consumption)."""
    return float(result.faa.mean())


def with_(spec: TransformerSpec, **kw) -> TransformerSpec:
    return replace(spec, **kw)
