"""A small made-up river, so that no test needs internet.

It lies at the equator, where one degree is the same length in every direction.
Positions are in km: ``at(40, 2)`` is 40 km east and 2 km north of the river's mouth.
"""

import geopandas as gpd
import numpy as np
import pyhydrosheds
import pytest
from shapely.geometry import LineString, box

DEGREE_KM = 111.195

#   id   upper end  lower end  drains itself  drains in all  flows into
PIECES = [
    (101, (20, 0), (0, 0), 100, 10_000, 0),
    (102, (50, 0), (20, 0), 200, 8_000, 101),
    (103, (20, 30), (20, 0), 1_900, 1_900, 101),
    (104, (90, 0), (50, 0), 3_000, 3_000, 102),
    (105, (50, -40), (50, 0), 4_800, 4_800, 102),
    (106, (0, 60), (-10, 60), 8, 8, 0),
    (107, (30, 100), (0, 100), 300, 300, 0),
]


def at(x, y):
    """(latitude, longitude) of a place, given in km from the mouth of the main river."""
    return y / DEGREE_KM, x / DEGREE_KM


def make_rivers(first_id=20_000_000, east=0):
    """The pieces as HydroRIVERS would publish them, in no particular order."""
    pieces = [PIECES[i] for i in (3, 0, 6, 2, 5, 1, 4)]
    lines = [
        LineString([(at(*p)[1] + east, at(*p)[0]) for p in (upper, lower)])
        for _, upper, lower, *_ in pieces
    ]
    return gpd.GeoDataFrame(
        {
            "HYRIV_ID": [first_id + p[0] for p in pieces],
            "NEXT_DOWN": [first_id + p[5] if p[5] else 0 for p in pieces],
            "LENGTH_KM": [float(np.hypot(*np.subtract(p[1], p[2]))) for p in pieces],
            "CATCH_SKM": [float(p[3]) for p in pieces],
            "UPLAND_SKM": [float(p[4]) for p in pieces],
        },
        geometry=lines,
        crs="EPSG:4326",
    )


@pytest.fixture
def rivers():
    return make_rivers()
