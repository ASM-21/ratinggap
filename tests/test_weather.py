"""Track 2: the bundled typical-year files load as complete, physical hourly years."""
import numpy as np

from ratinggap.weather import STATIONS


def test_three_complete_years(stations):
    assert set(stations) == set(STATIONS)
    for key, wx in stations.items():
        assert len(wx) == 8760, key
        for col in ("t_air_c", "wind_ms", "wind_dir_deg", "dni", "dhi", "zenith_deg", "month",
                    "source_year", "wind_measured"):
            assert col in wx, (key, col)
        assert wx["t_air_c"].between(-50, 50).all(), key
        assert wx["wind_ms"].between(0, 40).all(), key
        # Beam light with the sun far below the horizon at mid-hour means the
        # time labels are off (this caught a one-hour TMY2 shift).
        assert (wx.loc[wx["zenith_deg"] > 100, "dni"] == 0).all(), key
        dark = wx.loc[wx["zenith_deg"] > 90, "dni"].sum() / wx["dni"].sum()
        assert dark < 0.01, key
        assert np.isfinite(wx["source_year"]).all(), key
