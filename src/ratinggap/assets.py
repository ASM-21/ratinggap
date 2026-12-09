"""Conductor library. Every number carries the source it came from.

Only conductors whose properties come from an open, citable source are included.
Code-word conductors such as Hawk and Linnet are added when a free catalog value is
pinned; until then the NREL voltage-class rows stand in and are labelled by source,
not by a code word their dimensions merely resemble.
"""

from __future__ import annotations

from dataclasses import dataclass

import linerate

NAN = float("nan")


@dataclass(frozen=True)
class ConductorSpec:
    name: str
    diameter_m: float
    r_t1_ohm_per_m: float  # AC resistance at t1
    r_t2_ohm_per_m: float  # AC resistance at t2
    t1_c: float
    t2_c: float
    core_diameter_m: float
    outer_strand_diameter_m: float
    source: str

    def to_linerate(self, emissivity: float, absorptivity: float) -> linerate.Conductor:
        return linerate.Conductor(
            core_diameter=self.core_diameter_m,
            conductor_diameter=self.diameter_m,
            outer_layer_strand_diameter=self.outer_strand_diameter_m,
            emissivity=emissivity,
            solar_absorptivity=absorptivity,
            temperature1=self.t1_c,
            temperature2=self.t2_c,
            resistance_at_temperature1=self.r_t1_ohm_per_m,
            resistance_at_temperature2=self.r_t2_ohm_per_m,
            aluminium_cross_section_area=NAN,
            constant_magnetic_effect=1,
            current_density_proportional_magnetic_effect=0,
            max_magnetic_core_relative_resistance_increase=1,
        )


DRAKE = ConductorSpec(
    name="Drake 795 kcmil 26/7 ACSR",
    diameter_m=0.02812,
    r_t1_ohm_per_m=7.284e-5,
    r_t2_ohm_per_m=8.689e-5,
    t1_c=25.0,
    t2_c=75.0,
    core_diameter_m=10.4e-3,
    outer_strand_diameter_m=4.4e-3,
    source=(
        "IEEE 738 Annex B worked example inputs as encoded in statnett/linerate "
        "tests/acceptance_tests/test_ieee_ampacity_cases.py (commit b38ddfc)"
    ),
)

NREL_69KV_CLASS = ConductorSpec(
    name="NREL 69 kV representative ACSR",
    diameter_m=0.0183,
    r_t1_ohm_per_m=0.000170,
    r_t2_ohm_per_m=0.000203,
    t1_c=25.0,
    t2_c=75.0,
    core_diameter_m=NAN,
    outer_strand_diameter_m=NAN,
    source=(
        "NREL/DynamicLineRatings data/kv_to_conductor_props.csv, 69 kV row "
        "(commit d8e443e), AC resistance at 25 and 75 deg C"
    ),
)

CONDUCTORS = {"drake": DRAKE, "nrel_69kv": NREL_69KV_CLASS}
