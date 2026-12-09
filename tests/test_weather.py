"""Weather adapter: provenance, parsing, calm flag."""

import gzip
import shutil

import numpy as np
import pytest

from ratinggap import weather

SITES = {s.site_id: s for s in weather.load_manifest()}


def test_manifest_has_seven_sites_none_in_pennsylvania():
    assert len(SITES) == 7
    for s in SITES.values():
        assert "_PA_" not in s.source_path  # employer-distance rule: no sites in the excluded state


@pytest.mark.parametrize("site_id", sorted(SITES))
def test_every_site_loads_with_verified_hash(site_id):
    meta, df = weather.load_site(SITES[site_id])
    assert len(df) == 8760
    assert set(df.columns) >= {"time_utc", "ambient_c", "wind_ms", "wind_dir_deg", "ghi_wm2", "calm"}
    assert df.time_utc.is_monotonic_increasing
    assert (df.ghi_wm2 >= 0).all() and (df.wind_ms >= 0).all()


def test_phoenix_header_and_time_alignment():
    meta, df = weather.load_site(SITES["phoenix"])
    assert (meta["latitude"], meta["longitude"], meta["tz_hours"], meta["elevation_m"]) == (33.45, -111.98, -7.0, 337.0)
    # first row is local hour ending 01:00 on Jan 1, so its midpoint is 07:30 UTC
    assert df.time_utc.iloc[0] == np.datetime64("2017-01-01T07:30:00")


def test_hash_mismatch_is_refused(tmp_path):
    site = SITES["helena"]
    with pytest.raises(ValueError, match="sha256"):
        weather.read_epw(weather.DATA_DIR / site.file, expected_sha256="0" * 64)


def test_calm_flag_marks_reported_zero_wind_only():
    _, df = weather.load_site(SITES["oklahoma_city"])
    assert df.calm.equals(df.wind_ms == 0.0)
    assert df.calm.mean() == pytest.approx(0.0216, abs=5e-5)


def test_asos_threshold_is_two_knots():
    assert weather.ASOS_CALM_THRESHOLD_MS == pytest.approx(1.0289, abs=1e-4)
