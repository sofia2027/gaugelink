"""A made-up river that splits three times.

North leaves the main river and joins it again. South leaves further down and goes to the sea.
Third leaves North. Positions are in km, as in conftest.
"""

from heapq import heappop

import geopandas as gpd
import numpy as np
import pandas as pd
import pyhydrosheds
import pytest
from conftest import at
from shapely.geometry import LineString, box

import gaugelink as gl
from gaugelink import branches, rivers, walking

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
#   branch  leaves at  more points of the missing bit  leaves piece  first and last piece
SPLITS = [
    ("North", (58, 0), [], 202, 211, 212),
    ("South", (40, 0), [(38, -4)], 202, 221, 222),
    ("Third", (36, 9.6), [], 212, 231, 231),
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
            "last_id": [20_000_000 + s[5] for s in splits],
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
    assert splits.source.str.startswith("https://").all()


def test_every_split_is_on_the_list_once():
    # A branch can leave its river in two places, so its name may be there twice. But it never
    # starts twice with the same piece: the missing bits would have the same numbers.
    splits = branches.known()
    assert splits.branch_id.is_unique
    assert not splits.duplicated(["lat", "lon"]).any()


def test_no_branch_on_the_list_flows_back_above_its_split():
    splits = branches.known()
    first, last = splits.leaves_first.to_numpy()[:, None], splits.leaves_last.to_numpy()[:, None]
    starts = splits.starts_first.to_numpy()
    # Does the water of the split in this column get to the split in this row?
    gets_there = (first <= starts) & (starts < last)
    for _ in range(len(splits)):
        gets_there |= gets_there @ gets_there
    assert list(splits.branch[gets_there.diagonal()]) == []


def test_splits_gives_a_copy_without_the_numbers_for_walking():
    mine = gl.splits()
    assert list(mine.columns) == [c for c in branches.BY_HAND if c != "via"]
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


FED_TWICE = {
    "by one piece": (
        [("North", (58, 0), [], 202, 211, 212), ("Late", (45, 0), [], 202, 212, 212)],
        {211: 10_075, 212: 10_307.5},
        {"North": 10_025, "Late": 10_187.5},
    ),
    "by two pieces, one above the other": (
        [("North", (70, 0), [], 201, 211, 212), ("Late", (45, 0), [], 202, 212, 212)],
        {211: 7_550, 212: 10_307.5},
        {"North": 7_500, "Late": 10_187.5},
    ),
    # South gets 10,250 km2 from the main river, and 64 more that only North has.
    "by the river and by its other branch": (
        [
            ("North", (58, 0), [], 202, 211, 212),
            ("South", (40, 0), [], 202, 221, 222),
            ("Side", (36, 9.6), [], 212, 222, 222),
        ],
        {212: 10_145, 221: 10_360, 222: 10_624},
        {"South": 10_250, "Side": 10_089},
    ),
}


@pytest.mark.parametrize("order", [1, -1])
@pytest.mark.parametrize("splits, pieces, bits", FED_TWICE.values(), ids=FED_TWICE)
def test_land_that_reaches_a_branch_twice_counts_once(splits, pieces, bits, order):
    river_map = split_river()
    extended, _ = branches.add(river_map, rivers.number(river_map), numbered(splits[::order]))
    drains = extended[:9].set_index(extended.HYRIV_ID[:9] - 20_000_000).UPLAND_SKM
    assert {i: drains[i] for i in pieces} == pytest.approx(pieces, abs=0.1)
    missing = dict(zip([s[0] for s in splits[::order]], extended.UPLAND_SKM[9:]))
    assert {b: missing[b] for b in bits} == pytest.approx(bits, abs=0.1)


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


@pytest.mark.parametrize(
    "x, y, area, river_id",
    [
        (28, -13, 5_000, 20_000_221),  # on South, where 10,320 km2 drain to
        (39, -2, 5_000, 20_000_221),  # on its missing bit
        (28, -13, 300, None),  # so little may belong to a brook that the map leaves out
        (29, -14.1, 5_000, None),  # 1.5 km from South
        (30, 0, 5_000, None),  # on the main river
        (8, 0.3, 5_000, None),  # below the place where North joins it again
    ],
)
def test_an_agency_may_count_only_part_of_the_land_above_a_split(split_map, x, y, area, river_id):
    gauge = gl.place(table([("a", x, y)]).assign(drainage_area_km2=area)).iloc[0]
    assert gauge.sure == ("middle" if river_id else "none")
    if river_id:
        assert (gauge.river_id, gauge.drains_km2) == (river_id, area)
        assert gauge.why.startswith("published area counts only part of the land above a split")


def test_a_gauge_on_the_maps_own_pieces_keeps_its_numbers(placed, monkeypatch):
    numbers = ["river_id", "km_to_mouth", "branch_first", "branch_last"]
    on_map = ~placed.gauge.isin(["gap", "gap2"])
    monkeypatch.setattr(branches, "known", lambda: numbered().iloc[:0])
    without = gl.place(table())
    pd.testing.assert_frame_equal(
        pd.DataFrame(placed.loc[on_map, numbers]), pd.DataFrame(without.loc[on_map, numbers])
    )
    assert list(without.sure[~on_map]) == ["none", "none"]


# Walking. The distances are worked out by hand from the positions above.


def walked(found):
    return dict(zip(found.gauge, found.km)), dict(zip(found.gauge, found.branch))


def test_downstream_follows_every_branch(placed):
    down = gl.downstream(placed, "top")
    km, branch = walked(down)
    want = {
        "between": 30, "main": 50, "mouth": 70,  # the river itself
        "gap": 25.35, "north": 56.53,  # 22 km to the split, then down North
        "gap2": 42.24, "south": 57.93, "sea": 82.70,  # 40 km to the split, then down South
        "third": 64.76,  # over North
    }  # fmt: skip
    assert km == pytest.approx(want, abs=0.011)
    assert list(down.km) == sorted(down.km)
    assert {b: [g for g in want if branch[g] == b] for b in set(branch.values())} == {
        "": ["between", "main", "mouth"],
        "North": ["gap", "north"],
        "South": ["gap2", "south", "sea"],
        "Third": ["third"],
    }


def test_the_name_of_a_branch_ends_where_it_flows_into_another_river(placed, monkeypatch):
    # The same river, but its lowest piece on that side belongs to the river that South meets.
    splits = numbered([(*s[:5], 221) if s[0] == "South" else s for s in SPLITS])
    before = gl.downstream(placed, "top")
    monkeypatch.setattr(branches, "known", lambda: splits)
    down = gl.downstream(placed, "top")
    _, branch = walked(down)
    assert (branch["gap2"], branch["south"], branch["sea"]) == ("South", "South", "")
    pd.testing.assert_frame_equal(down.drop(columns="branch"), before.drop(columns="branch"))
    links = linked(gl.links(placed))
    assert links["gap2", "south"][1] == "South" and links["south", "sea"][1] == ""


def test_downstream_from_a_branch_stays_on_it(placed):
    assert list(gl.downstream(placed, "south").gauge) == ["sea"]
    assert list(gl.downstream(placed, "main").gauge) == ["mouth"]
    km, _ = walked(gl.downstream(placed, "gap"))
    assert km == pytest.approx({"north": 31.17, "mouth": 52.83, "third": 39.41}, abs=0.011)


def test_upstream_from_a_branch_reaches_the_river_above_the_split(placed):
    up = gl.upstream(placed, "sea")
    km, branch = walked(up)
    want = {"south": 24.77, "brook": 40.40, "gap2": 40.47, "between": 52.70, "top": 82.70}
    assert km == pytest.approx(want, abs=0.011)
    assert list(up.km) == sorted(up.km)
    assert branch == {"south": "South", "brook": "", "gap2": "South", "between": "", "top": ""}


def test_upstream_below_the_place_where_a_branch_joins_again(placed):
    km, _ = walked(gl.upstream(placed, "mouth"))
    want = {"main": 20, "north": 21.66, "between": 40, "gap": 52.83, "top": 70}
    assert km == pytest.approx(want, abs=0.011)


def test_a_branch_can_join_another_branch_partway(split_map, monkeypatch):
    # Late leaves the river 13 km below North, and flows 13 km to the middle of North.
    splits = numbered([SPLITS[0], ("Late", (45, 0), [], 202, 212, 212)])
    monkeypatch.setattr(branches, "known", lambda: splits)
    placed = gl.place(table([*GAUGES, ("late", 42.5, 6)]))
    km, branch = walked(gl.downstream(placed, "between"))
    assert km == pytest.approx({"late": 11.5, "main": 20, "north": 29.66, "mouth": 40}, abs=0.011)
    assert branch == {"late": "Late", "main": "", "north": "North", "mouth": ""}
    km, _ = walked(gl.upstream(placed, "north"))
    want = {"late": 18.16, "between": 29.66, "gap": 31.17, "top": 56.53}
    assert km == pytest.approx(want, abs=0.011)
    assert list(gl.downstream(placed, "gap").gauge) == ["north", "mouth"]


def test_two_gauges_where_a_branch_starts_on_the_map_keep_their_order(split_map):
    # "gap" is on the missing bit and "begin" on the piece below it, less than a metre apart.
    placed = gl.place(table([*GAUGES, ("begin", 54.9, 6.04)]))
    placed.loc[placed.gauge.isin(["gap", "begin"]), "km_to_mouth"] = 59.479
    assert list(gl.downstream(placed, "gap").gauge[:2]) == ["begin", "north"]
    assert list(gl.upstream(placed, "begin").gauge) == ["gap", "top"]


def test_a_side_stream_is_not_above_the_missing_bit(placed):
    assert list(gl.upstream(placed, "gap2").gauge) == ["between", "top"]
    assert list(gl.downstream(placed, "brook").gauge) == ["south", "sea"]


def test_up_and_down_agree_for_every_pair(placed):
    ups = {(a, b, km) for b in placed.gauge for a, km in gl.upstream(placed, b)[["gauge", "km"]].values}
    downs = {(a, b, km) for a in placed.gauge for b, km in gl.downstream(placed, a)[["gauge", "km"]].values}
    assert ups == downs and len(ups) == 24


def test_a_gauge_right_at_a_split_is_above_it(split_map):
    placed = gl.place(table([("split", 58, 0), *GAUGES]))
    assert placed.km_to_mouth[0] == 58
    km, _ = walked(gl.downstream(placed, "split"))
    assert km["gap"] == pytest.approx(3.35, abs=0.011) and len(km) == 9


def test_a_table_from_an_older_version_finds_the_branches_too(placed, monkeypatch):
    splits = branches.known()
    monkeypatch.setattr(branches, "known", lambda: splits.iloc[:0])
    older = gl.place(table())
    monkeypatch.setattr(branches, "known", lambda: splits)
    km, _ = walked(gl.downstream(older, "top"))
    want, _ = walked(gl.downstream(placed, "top"))
    assert km == {gauge: want[gauge] for gauge in want if gauge not in ("gap", "gap2")}


def test_a_saved_and_a_filtered_table_find_the_branches_too(placed, tmp_path):
    some = placed[placed.gauge.isin(["top", "sea", "third"])]
    some.to_csv(tmp_path / "placed.csv", index=False)
    for mine in (some, tmp_path / "placed.csv"):
        km, branch = walked(gl.downstream(mine, "top"))
        assert km == pytest.approx({"third": 64.76, "sea": 82.70}, abs=0.011)
        assert branch == {"third": "Third", "sea": "South"}


# Links


def linked(links):
    return {(a, None if pd.isna(b) else b): (km, branch) for a, b, km, branch in links.drop(columns="site").values}


def test_links_has_a_row_for_each_next_gauge(placed):
    links = gl.links(placed)
    assert list(links.columns) == ["gauge", "site", "next_site", "km", "branch"]
    found = linked(links)
    want = {
        ("top", "between"): (30, ""),
        ("top", "gap"): (25.35, "North"),
        ("between", "main"): (20, ""),
        ("between", "gap2"): (12.24, "South"),
        ("main", "mouth"): (20, ""),
        ("mouth", None): (np.nan, ""),
        ("gap", "north"): (31.17, "North"),
        ("gap", "third"): (39.41, "Third"),
        ("north", "mouth"): (21.66, ""),
        ("gap2", "south"): (15.70, "South"),
        ("south", "sea"): (24.77, "South"),
        ("sea", None): (np.nan, ""),
        ("brook", "south"): (15.63, "South"),
        ("third", None): (np.nan, ""),
    }
    assert {pair: branch for pair, (_, branch) in found.items()} == {pair: b for pair, (_, b) in want.items()}
    assert {p: km for p, (km, _) in found.items()} == pytest.approx(
        {p: km for p, (km, _) in want.items()}, abs=0.011, nan_ok=True
    )


def test_the_next_gauge_on_the_river_itself_comes_first(placed):
    links = gl.links(placed)
    assert list(links.next_site[links.gauge == "top"]) == ["between", "gap"]
    assert list(links.gauge.drop_duplicates()) == list(placed.gauge)


def test_links_and_downstream_give_the_same_distance(placed):
    for gauge, _, following, km, branch in gl.links(placed).dropna(subset="next_site").values:
        down = gl.downstream(placed, gauge).set_index("gauge")
        assert (down.km[following], down.branch[following]) == (km, branch)


def test_two_splits_with_no_gauge_in_between_give_three_next_gauges(placed):
    some = placed[placed.gauge.isin(["top", "main", "north", "sea", "third"])]
    links = gl.links(some)
    assert set(links.next_site[links.gauge == "top"]) == {"main", "north", "sea", "third"}


def test_a_branch_without_gauges_joins_again_only_once(placed):
    some = placed[placed.gauge.isin(["top", "mouth"])]
    links = gl.links(some)
    assert list(links.next_site[:1]) == ["mouth"] and list(links.km[:1]) == [70]
    assert len(links) == 2


def test_a_branch_that_has_the_only_gauge_below(placed):
    links = gl.links(placed[placed.gauge.isin(["top", "sea"])])
    assert list(links.next_site[:1]) == ["sea"] and links.km[0] == pytest.approx(82.70, abs=0.011)


def test_many_splits_in_a_row_are_quick(monkeypatch):
    # Each branch joins again, so there are 2 ** 40 ways from the first to the last gauge.
    count = 40
    splits = pd.DataFrame(
        {
            "branch": [f"Branch {i}" for i in range(count)],
            "leaves_first": 1,
            "leaves_last": 1000,
            "leaves_km": [1000.0 - 10 * i for i in range(count)],
            "starts_first": [100 + 10 * i for i in range(count)],
            "starts_km": [1000.5 - 10 * i for i in range(count)],
            "ends_first": [100 + 10 * i for i in range(count)],
        }
    )
    monkeypatch.setattr(branches, "known", lambda: splits)
    steps = iter(range(1000))
    monkeypatch.setattr(walking, "heappop", lambda ways: next(steps) >= 0 and heappop(ways))
    placed = pd.DataFrame(
        {
            "gauge": ["top", "mouth"],
            "site": ["top", "mouth"],
            "km_to_mouth": [1200.0, 5.0],
            "drains_km2": [1.0, 2.0],
            "sure": "high",
            "why": "",
            "branch_first": [2, 1],
            "branch_last": [99, 1000],
        }
    )
    links = gl.links(placed)
    assert list(links.next_site[:1]) == ["mouth"] and list(links.km[:1]) == [1195] and len(links) == 2


def test_direct_means_that_there_is_a_link(placed):
    pairs = {(a, b) for a, b in gl.links(placed)[["gauge", "next_site"]].dropna().values}
    for b in placed.gauge:
        up = gl.upstream(placed, b)
        assert {(a, b) for a in up.gauge[up.direct]} == {pair for pair in pairs if pair[1] == b}
        assert up.direct.dtype == bool
