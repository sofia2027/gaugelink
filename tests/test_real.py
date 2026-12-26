"""One small real river map (24 MB with the outlines, downloaded once)."""

import pandas as pd
import pytest

import gaugelink as gl


@pytest.mark.network
def test_two_gauges_on_the_largest_river_of_greenland():
    # The middle of two river pieces, by true distances. The five pieces in between are 5.51 km long in all, and
    # half of the pieces themselves is 1.435 and 3.035 km: 9.98 km.
    gauges = pd.DataFrame(
        {
            "station_id": ["upper", "lower"],
            "latitude": [77.5521, 77.6045],
            "longitude": [-22.4411, -22.2205],
        }
    )
    placed = gl.place(gauges)
    assert list(placed.river_id) == [90_027_651, 90_027_424]
    assert placed.km_to_river.max() < 0.05
    assert list(placed.sure) == ["high", "high"]
    down = gl.downstream(placed, "upper")
    assert list(down.gauge) == ["lower"]
    assert down.km[0] == pytest.approx(9.98, abs=0.05)
