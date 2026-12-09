"""Static-error slice: decomposition identities, calm bracket, and headline drift."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ratinggap import physics, static_error as se, weather
from ratinggap.assets import DRAKE

ROOT = Path(__file__).resolve().parents[1]
HEADLINE = json.loads((ROOT / "results" / "headline.json").read_text())
BY_CASE = pd.read_csv(ROOT / "results" / "static_error_by_case.csv")
SITES = {s.site_id: s for s in weather.load_manifest()}


@pytest.fixture(scope="module")
def phoenix():
    return weather.load_site(SITES["phoenix"])


def test_shapley_contributions_sum_to_total(phoenix):
    meta, df = phoenix
    out = se.evaluate(meta, df, se.Case(DRAKE, 0.5, 0.5, 75.0, 0.0), 45.0)
    resid = out.phi_wind + out.phi_ambient + out.phi_solar - out.log_ratio
    assert float(np.abs(resid).max()) < 1e-12


def test_all_static_inputs_reproduce_static_rating(phoenix):
    meta, df = phoenix
    span = physics.make_span(DRAKE, 0.5, 0.5, meta["latitude"], meta["longitude"], meta["elevation_m"], 90.0)
    static = physics.static_ampacity(span, 75.0)
    n = 24
    perp = np.full(n, span.conductor_azimuth + np.pi / 2)
    again = physics.ampacity(span, df.time_utc.to_numpy()[:n], np.full(n, 40.0), np.full(n, 0.61), perp, 75.0,
                             fixed_intensity_wm2=1000.0)
    assert np.allclose(again, static, atol=0.02)


def test_calm_bracket_is_ordered_everywhere():
    key = ["site_id", "conductor", "surface"]
    lo = BY_CASE[BY_CASE.calm_treatment == "calm_1.03"].set_index(key).unsafe_share
    hi = BY_CASE[BY_CASE.calm_treatment == "calm_0"].set_index(key).unsafe_share
    assert (hi >= lo).all()


def test_results_cover_full_grid():
    assert len(BY_CASE) == 7 * 2 * 2 * 2


@pytest.mark.parametrize("site_id", sorted(SITES))
def test_headline_recomputes(site_id):
    """Fails on drift in either direction: code changed without rerunning, or results edited by hand."""
    meta, df = weather.load_site(SITES[site_id])
    got = {}
    for name, calm in (("high", se.CALM_LOW_MS), ("low", se.CALM_HIGH_MS)):
        lines = pd.concat([se.evaluate(meta, df, se.Case(DRAKE, 0.5, 0.5, 75.0, calm), az) for az in se.AZIMUTHS_DEG])
        got[name] = se.summarize(lines)
    want = HEADLINE["sites"][site_id]
    assert round(got["low"]["unsafe_share"], 4) == want["unsafe_share_low"]
    assert round(got["high"]["unsafe_share"], 4) == want["unsafe_share_high"]
    assert round(got["high"]["median_headroom_safe"], 4) == want["median_headroom_safe_high"]
    assert round(got["high"]["var_share_wind"], 4) == want["var_share_wind_high"]
    assert round(got["high"]["night_share_of_unsafe"], 4) == want["night_share_of_unsafe_high"]


def test_wind_dominates_error_variance_in_every_drake_case():
    d = BY_CASE[BY_CASE.conductor == "drake"]
    assert (d.var_share_wind > 0.6).all()
    assert (d.var_share_wind > d.var_share_ambient).all()
