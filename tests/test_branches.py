"""A made-up river that splits three times.

North leaves the main river and joins it again. South leaves further down and goes to the sea.
Third leaves North. Positions are in km, as in conftest.
"""

import geopandas as gpd
import numpy as np
import pandas as pd
import pyhydrosheds
import pytest
from conftest import at
from shapely.geometry import LineString, box

import gaugelink as gl
from gaugelink import branches, rivers

#   id   upper end  lower end  drains itself  drains in all  flows into
PIECES = [
    (201, (100, 0), (60, 0), 10_000, 10_000, 202),
    (202, (60, 0), (20, 0), 500, 10_500, 203),
    (203, (20, 0), (0, 0), 100, 10_720, 0),
    (211, (55, 6), (40, 12), 50, 50, 212),
    (212, (40, 12), (20, 0), 70, 120, 203),
    (221, (36, -6), (20, -20), 80, 110, 222),
    (222, (20, -20), (0, -40), 200, 310, 0),
    (223, (44, -12), (36, -6), 30, 30, 221),
    (231, (33, 13), (20, 30), 40, 40, 0),
]
#   branch  leaves at  more points of the missing bit  leaves piece  starts with piece
SPLITS = [
    ("North", (58, 0), [], 202, 211),
    ("South", (40, 0), [(38, -4)], 202, 221),
    ("Third", (36, 9.6), [], 212, 231),
]


def split_river():
    order = [4, 0, 7, 2, 8, 5, 1, 6, 3]
    pieces = [PIECES[i] for i in order]
    return gpd.GeoDataFrame(
        {
            "HYRIV_ID": [20_000_000 + p[0] for p in pieces],
            "NEXT_DOWN": [20_000_000 + p[5] if p[5] else 0 for p in pieces],
            "LENGTH_KM": [float(np.hypot(*np.subtract(p[1], p[2]))) for p in pieces],
            "CATCH_SKM": [float(p[3]) for p in pieces],
            "UPLAND_SKM": [float(p[4]) for p in pieces],
            "ORD_STRA": 1,
        },
        geometry=[LineString([at(*p[1])[::-1], at(*p[2])[::-1]]) for p in pieces],
        crs="EPSG:4326",
    )


def listed(splits=SPLITS):
    """The splits as they are written down by hand, without the numbers."""
    return pd.DataFrame(
        {
            "region": "europe",
            "river": "Main",
            "branch": [s[0] for s in splits],
            "lat": [at(*s[1])[0] for s in splits],
            "lon": [at(*s[1])[1] for s in splits],
            "via": ["; ".join("{} {}".format(*at(*p)) for p in s[2]) for s in splits],
            "river_id": [20_000_000 + s[3] for s in splits],
            "branch_id": [20_000_000 + s[4] for s in splits],
            "source": "made up",
        }
    )


def numbered(splits=SPLITS):
    """The same with the numbers that splits.csv keeps."""
    river_map = split_river()
    by_hand = listed(splits)
    found = branches.locate(by_hand, river_map, rivers.number(river_map))
    return pd.concat([by_hand, found[branches.NUMBERS]], axis=1)


@pytest.fixture
def split_map(monkeypatch):
    """The river above in place of the download, with its splits in place of the real ones."""
    land = gpd.GeoDataFrame({"HYBAS_ID": [1]}, geometry=[box(-1, -1, 1, 1)], crs="EPSG:4326")
    away = land.translate(90)
    monkeypatch.setattr(pyhydrosheds, "rivers", lambda region, **options: split_river())
    monkeypatch.setattr(
        pyhydrosheds,
        "basins",
        lambda region, level, **options: land if region == "europe" else land.set_geometry(away),
    )
    splits = numbered()
    monkeypatch.setattr(branches, "known", lambda: splits)


# The list that comes with gaugelink


def test_the_list_of_splits_is_complete():
    splits = branches.known()
    assert list(splits.columns) == [*branches.BY_HAND, *branches.NUMBERS]
    assert not splits.drop(columns="via").isna().any(axis=None)
    assert set(splits.region) <= set(pyhydrosheds.REGIONS)
    assert splits.branch_id.is_unique and not splits.duplicated(["river", "branch"]).any()
    assert splits.source.str.startswith("https://").all()


def test_splits_gives_a_copy_without_the_numbers_for_walking():
    mine = gl.splits()
    assert list(mine.columns) == ["region", "river", "branch", "lat", "lon", "river_id", "branch_id", "source"]
    mine.loc[:, "branch"] = "changed"
    assert "changed" not in set(gl.splits().branch)


# On the map


def test_the_pieces_of_a_branch_drain_the_land_above_the_split():
    river_map = split_river()
    network = rivers.number(river_map)
    extended, _ = branches.add(river_map, network, numbered())
    drains = extended[:9].set_index(extended.HYRIV_ID[:9] - 20_000_000).UPLAND_SKM
    # The land above North is 10,000 plus a twentieth of 500 km2, above South plus a half.
    # Third takes the land above North, and 50 plus a fifth of 70 km2 of North itself.
    want = {211: 10_075, 212: 10_145, 221: 10_360, 222: 10_560, 231: 10_129}
    assert {i: drains[i] for i in want} == pytest.approx(want, abs=0.1)
    # Main river, side stream, and the river below the place where North joins it again
    same = {201: 10_000, 202: 10_500, 203: 10_720, 223: 30}
    assert {i: drains[i] for i in same} == same


def test_the_missing_bits_are_pieces_of_their_own():
    river_map = split_river()
    network = rivers.number(river_map)
    extended, longer = branches.add(river_map, network, numbered())
    north, south, third = [extended.iloc[i] for i in (9, 10, 11)]
    assert north.HYRIV_ID == north.NEXT_DOWN == 20_000_211
    ends = np.array([at(58, 0)[::-1], at(55, 6)[::-1]])
    assert np.array(north.geometry.coords) == pytest.approx(ends)
    assert len(south.geometry.coords) == 3
    assert north.LENGTH_KM == pytest.approx(6.708, abs=0.001)
    assert south.LENGTH_KM == pytest.approx(7.301, abs=0.001)
    assert (north.UPLAND_SKM, south.UPLAND_SKM) == pytest.approx((10_025, 10_250), abs=0.1)
    assert third.UPLAND_SKM == pytest.approx(10_089, abs=0.1)
    # They end where the branch starts on the map: 59.479 km before the end of North.
    assert longer.km_below[9] == pytest.approx(59.479, abs=0.001)
    first_piece = list(river_map.HYRIV_ID).index(20_000_211)
    assert longer.first[9] == longer.last[9] == network.first[first_piece]


def test_the_river_map_and_its_numbers_are_not_changed():
    river_map = split_river()
    network = rivers.number(river_map)
    before = river_map.copy()
    extended, longer = branches.add(river_map, network, numbered())
    pd.testing.assert_frame_equal(pd.DataFrame(river_map), pd.DataFrame(before))
    assert len(extended) == 12 and list(longer.first[:9]) == list(network.first)


def test_a_region_without_splits_stays_as_it_is():
    river_map = split_river()
    network = rivers.number(river_map)
    same = branches.add(river_map, network, numbered().iloc[:0])
    assert same[0] is river_map and same[1] is network


@pytest.mark.parametrize("column, value", [("branch_id", 20_000_999), ("starts_first", 7), ("leaves_km", 1.0)])
def test_a_river_map_that_does_not_fit_the_list_is_explained(column, value):
    river_map = split_river()
    wrong = numbered()
    wrong.loc[1, column] = value
    with pytest.raises(RuntimeError, match="update"):
        branches.add(river_map, rivers.number(river_map), wrong)


# Gauges on the branches

#   id       x, y in km
GAUGES = [
    ("top", 80, 0),  # above all splits
    ("between", 50, 0),  # between North and South
    ("main", 30, 0),
    ("mouth", 10, 0),  # below the place where North joins again
    ("gap", 56.5, 3),  # on the missing bit of North
    ("north", 30, 6),  # below the place where Third leaves
    ("gap2", 39, -2),  # on the missing bit of South
    ("south", 28, -13),
    ("sea", 10, -30),
    ("brook", 40, -9),  # joins South where that starts on the map
    ("third", 26.5, 21.5),
]


def table(gauges=GAUGES):
    lat, lon = zip(*(at(x, y) for _, x, y in gauges))
    return pd.DataFrame({"gauge": [g[0] for g in gauges], "lat": lat, "lon": lon})


@pytest.fixture
def placed(split_map):
    return gl.place(table())


def test_a_gauge_on_a_branch_drains_the_land_above_the_split(placed):
    drains = placed.set_index("gauge").drains_km2
    # North at the middle of its second piece: 10,025 above the split, 50 and half of 70 km2.
    want = {"north": 10_110, "south": 10_320, "sea": 10_460, "third": 10_109, "main": 10_375, "brook": 20}
    assert {g: drains[g] for g in want} == pytest.approx(want, abs=0.1)


def test_a_gauge_on_a_missing_bit_finds_its_branch(placed):
    gap = placed.set_index("gauge").loc["gap"]
    assert gap.river_id == 20_000_211 and gap.sure == "high"
    assert (gap.river_lat, gap.river_lon) == pytest.approx(at(56.5, 3), abs=1e-6)
    assert gap.km_to_river < 0.001
    assert gap.km_to_mouth == pytest.approx(62.833, abs=0.002)
    assert gap.drains_km2 == pytest.approx(10_025, abs=0.1)
    assert placed.branch_first.dtype == placed.branch_last.dtype == "Int64"


def test_a_gauge_on_the_maps_own_pieces_keeps_its_numbers(placed, monkeypatch):
    numbers = ["river_id", "km_to_mouth", "branch_first", "branch_last"]
    on_map = ~placed.gauge.isin(["gap", "gap2"])
    monkeypatch.setattr(branches, "known", lambda: numbered().iloc[:0])
    without = gl.place(table())
    pd.testing.assert_frame_equal(
        pd.DataFrame(placed.loc[on_map, numbers]), pd.DataFrame(without.loc[on_map, numbers])
    )
    assert list(without.sure[~on_map]) == ["none", "none"]
