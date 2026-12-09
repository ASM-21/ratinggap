"""Session 2: actual-year sources, height correction, cloud model, and pinned results."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ratinggap import physics, static_error as se, weather
from ratinggap.assets import DRAKE

ROOT = Path(__file__).resolve().parents[1]
H = json.loads((ROOT / "results" / "actual_year_headline.json").read_text())
R = pd.read_csv(ROOT / "results" / "actual_year_by_case.csv")


def test_log_law_height_correction():
    assert weather.height_correct(3.0, 10.0, 10.0) == pytest.approx(3.0)
    f = float(weather.height_correct(1.0, 2.0, 10.0, 0.03))
    assert f == pytest.approx(np.log(10 / 0.03) / np.log(2 / 0.03), rel=1e-12)
    assert f == pytest.approx(1.383, abs=1e-3)


def test_kasten_czeplak_endpoints():
    clear = np.array([800.0, 800.0, 800.0])
    out = physics.kasten_czeplak_ghi(clear, [0, 8, 9])
    assert out.tolist() == pytest.approx([800.0, 200.0, 200.0])


def test_clear_sky_ghi_day_and_night():
    t = np.array([np.datetime64("2017-06-21T19:30"), np.datetime64("2017-06-21T07:30")])  # Phoenix noon, Phoenix 00:30
    g = physics.ieee_clear_sky_ghi(33.45, -111.98, 0.0, t)
    assert g[0] > 900 and g[1] == 0.0


def test_nsrdb_subset_provenance_and_scaling():
    sites = weather.nsrdb_sites()
    assert len(sites) == 8
    assert not ((sites.latitude.round(2) == 40.73) & (sites.longitude.round(2) == -77.94)).any()
    for sid in sites.site_id:
        meta, df = weather.load_nsrdb(sid)
        assert len(df) == 17520 and meta["anemometer_height_m"] == 2.0
        assert 1.5 < df.wind_ms.mean() < 4.5  # scale factor applied
        assert not df.calm.any()


def test_bdg2_loader_alignment_and_flags():
    meta, df = weather.load_bdg2("tempe_az", 2017)
    assert meta["hours_kept"] == meta["hours_in_year"] == 8760
    assert not (df.dir_unknown & df.calm).any()
    clear = physics.ieee_clear_sky_ghi(meta["latitude"], meta["longitude"], 0.0, df.time_utc.to_numpy())
    assert (df.ghi_wm2 <= clear + 1e-9).all()
    hour = pd.to_datetime(df.time_utc).dt.hour
    assert df.groupby(hour).ghi_wm2.mean().idxmax() == 19  # local solar noon in UTC for Tempe


def test_bdg2_brackets_are_ordered():
    b = R[R.source == "bdg2"].pivot_table(index=["site_id", "year"], columns="bracket", values="unsafe_share")
    assert (b.optimistic <= b.pessimistic_calm_only + 1e-12).all()
    assert (b.pessimistic_calm_only <= b.pessimistic + 1e-12).all()
    assert (b.pessimistic_clear_sky >= b.pessimistic - 1e-12).all()


def test_wind_dominates_every_actual_year_case():
    a = R[R.source != "tmy3"]
    assert (a.var_share_wind >= 0.75).all() and (a.var_share_ambient <= 0.25).all()


def _unsafe(meta, df, **kw):
    lines = pd.concat([se.evaluate(meta, df, se.Case(DRAKE, 0.5, 0.5, 75.0, **kw), az) for az in se.AZIMUTHS_DEG])
    return round(se.summarize(lines)["unsafe_share"], 4)


def test_headline_recomputes_tempe_2017():
    meta, df = weather.load_bdg2("tempe_az", 2017)
    q = H["same_metro_pairs"]["phoenix"]
    assert _unsafe(meta, df, calm_ms=se.CALM_HIGH_MS, unknown_dir="perpendicular") == q["2017"][0]
    assert _unsafe(meta, df, calm_ms=0.0, unknown_dir="parallel") == q["2017"][1]
    assert _unsafe(meta, df, calm_ms=0.0, unknown_dir="perpendicular") == q["calm_only_2017"]


def test_headline_recomputes_orlando_tmy3():
    site = {s.site_id: s for s in weather.load_manifest(which=None)}["orlando"]
    meta, df = weather.load_site(site)
    assert _unsafe(meta, df, calm_ms=0.0, unknown_dir="parallel") == H["same_metro_pairs"]["orlando"]["tmy3"][1]


@pytest.mark.parametrize("sid", ["goodwin_creek_ms", "sioux_falls_sd"])
def test_headline_recomputes_nsrdb(sid):
    meta, df = weather.load_nsrdb(sid, to_height_m=10.0)
    assert _unsafe(meta, df, calm_ms=se.CALM_HIGH_MS) == H["nsrdb_10m"][sid]
