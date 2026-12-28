import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from conftest import at
from shapely.geometry import LineString

from gaugelink import names
from gaugelink import rivers as rv

#: Which pieces the water of each piece passes, itself included. Read off the map by hand.
WAY = {
    101: {101},
    102: {102, 101},
    103: {103, 101},
    104: {104, 102, 101},
    105: {105, 102, 101},
    106: {106},
    107: {107},
}


def number_of(rivers):
    """The row of each piece, by the last digits of its id."""
    return {int(i) - 20_000_000: row for row, i in enumerate(rivers.HYRIV_ID)}


def choose(rivers, places, area=None, borrowed=False, namesakes=None):
    """Place gauges at (x, y), and answer with the short id of their river."""
    lat, lon = map(np.array, zip(*(at(*p) for p in places)))
    area = np.full(len(lat), np.nan) if area is None else np.broadcast_to(area, len(lat)).astype(float)
    borrowed = np.full(len(lat), borrowed)
    found, network = rv.near(rivers, lat, lon), rv.number(rivers)
    out = rv.choose(found, rivers, network, area, borrowed, namesakes)
    short = {row: i for i, row in number_of(rivers).items()}
    return out.assign(river=[short.get(p) for p in out.piece])


def one(rivers, x, y, area=None, borrowed=False):
    return choose(rivers, [(x, y)], area, borrowed).iloc[0]


def among(rivers, others, x, y, area=None, others_area=None):
    """The gauge at (x, y), when gauges at the other places have the same river name."""
    places = [(x, y), *others]
    lat, lon = map(np.array, zip(*(at(*p) for p in places)))
    name = np.full(len(places), "murray", dtype=object)
    namesakes = names.namesakes(name, np.arange(len(places)).astype(str), lat, lon)
    areas = [np.nan if a is None else a for a in (area, *[others_area] * len(others))]
    return choose(rivers, places, areas, namesakes=namesakes).iloc[0]


# Numbering


def test_everything_upstream_of_a_piece_is_one_range_of_numbers(rivers):
    net, row = rv.number(rivers), number_of(rivers)
    for a, way in WAY.items():
        for b in WAY:
            inside = net.first[row[b]] <= net.first[row[a]] < net.last[row[b]]
            assert inside == (b in way), (a, b)


def test_no_two_pieces_share_a_number(rivers):
    assert len(set(rv.number(rivers).first)) == len(rivers)


def test_numbers_stay_in_the_block_of_their_region(rivers):
    net = rv.number(rivers)
    assert net.first.min() >= 20_000_000 and net.last.max() < 30_000_000


def test_km_below_is_the_length_of_the_way_to_the_end(rivers):
    net, row = rv.number(rivers), number_of(rivers)
    want = {101: 0, 102: 20, 103: 20, 104: 50, 105: 50, 106: 0, 107: 0}
    assert {i: net.km_below[r] for i, r in row.items()} == pytest.approx(want)


# Pieces near a gauge


def test_distance_to_the_line_and_place_along_it(rivers):
    lat, lon = at(40, 0.04)
    found = rv.near(rivers, np.array([lat]), np.array([lon]))
    assert list(found.piece) == [number_of(rivers)[102]]
    assert found.km[0] == pytest.approx(0.04, abs=0.001)
    assert found.along[0] == pytest.approx(1 / 3, abs=0.001)  # 10 of 30 km from the upper end


def test_the_point_on_the_river(rivers):
    lat, lon = at(40, 0.04)
    found = rv.near(rivers, np.array([lat]), np.array([lon]))
    assert (found.lat[0], found.lon[0]) == pytest.approx(at(40, 0), abs=1e-6)


def test_the_point_on_a_river_with_a_bend_in_the_far_north():
    line = LineString([(10, 70), (10.2, 70), (10.2, 70.2)])
    river = gpd.GeoDataFrame(geometry=[line], crs="EPSG:4326")
    found = rv.near(river, np.array([70.1]), np.array([10.21]))
    assert (found.lat[0], found.lon[0]) == pytest.approx((70.1, 10.2), abs=1e-6)


def test_only_rivers_within_5_km_are_found(rivers):
    lat, lon = map(np.array, zip(at(40, 4.9), at(40, 5.1)))
    assert list(rv.near(rivers, lat, lon).row) == [0]


def test_5_km_is_5_km_in_the_far_north_too():
    river = gpd.GeoDataFrame(geometry=[LineString([(10, 70.5), (10, 69.5)])], crs="EPSG:4326")
    degree = 111.195 * np.cos(np.radians(70))
    lon = 10 + np.array([4.9, 5.1]) / degree
    found = rv.near(river, np.array([70.0, 70.0]), lon)
    assert list(found.row) == [0] and found.km[0] == pytest.approx(4.9, abs=0.01)


def test_no_river_anywhere_near(rivers):
    lat, lon = at(40, -300)
    assert len(rv.near(rivers, np.array([lat]), np.array([lon]))) == 0


# Choosing with a published area


def test_an_area_that_fits_makes_it_sure(rivers):
    out = one(rivers, 40, 0.04, area=7_900)
    assert (out.river, out.sure) == (102, "high")
    assert "published area" in out.why and "40 m" in out.why


def test_the_area_beats_the_distance(rivers):
    # 100 m from the main river, 400 m from the side river that has the right size.
    assert one(rivers, 20.4, 0.1, area=1_900).river == 103
    assert one(rivers, 20.4, 0.1, area=8_000).river == 102


@pytest.mark.parametrize(
    ("area", "sure"),
    [(9_500, "high"), (9_700, "middle"), (11_900, "middle"), (12_100, "none")],
)
def test_the_further_off_the_area_the_less_sure(rivers, area, sure):
    # The river drains 8,000 km2 here: 20 % more is 9,600 and 50 % more is 12,000.
    assert one(rivers, 40, 0.04, area=area).sure == sure


def test_no_river_with_the_right_size(rivers):
    out = one(rivers, 40, 0.04, area=20_000)
    assert (out.river, out.sure) == (None, "none")
    assert "20,000 km²" in out.why


@pytest.mark.parametrize(
    ("area", "sure"), [(6_500, "none"), (7_000, "middle"), (30_000, "middle"), (59_000, "high")]
)
def test_below_a_split_the_area_counts_the_rivers_own_land_or_more(rivers, area, sure):
    # This piece has 8,000 km2 of its own. The other 52,000 km2 are above a split.
    rivers["OWN_SKM"] = rivers.UPLAND_SKM
    rivers.loc[rivers.HYRIV_ID == 20_000_102, "UPLAND_SKM"] = 60_000.0
    assert one(rivers, 35, 0, area).sure == sure


@pytest.mark.parametrize(
    ("y", "sure"), [(0.9, "high"), (1.1, "middle"), (1.9, "middle"), (2.1, "low")]
)
def test_the_further_away_the_less_sure(rivers, y, sure):
    assert one(rivers, 15, 100 + y, area=200).sure == sure


@pytest.mark.parametrize(("area", "sure"), [(9, "low"), (11, "middle"), (49, "middle"), (51, "high")])
def test_the_map_is_too_rough_for_small_streams(rivers, area, sure):
    assert one(rivers, 15, 100.04, area=area).sure == sure


def test_the_reason_says_when_the_area_is_the_twins(rivers):
    out = one(rivers, 40, 0.04, area=7_900, borrowed=True)
    assert out.sure == "high" and "twin" in out.why and "published" not in out.why


# Choosing by position alone


def test_on_a_large_river_with_nothing_larger_near(rivers):
    out = one(rivers, 40, 0.04)
    assert (out.river, out.sure) == (102, "high")
    assert "no published area" in out.why


@pytest.mark.parametrize(
    ("y", "sure"),
    [(0.24, "high"), (0.26, "middle"), (0.49, "middle"), (0.51, "low"), (0.99, "low"), (1.01, "none")],
)
def test_by_position_the_river_must_be_close(rivers, y, sure):
    assert one(rivers, 40, y).sure == sure


def test_the_larger_river_wins_when_both_are_near(rivers):
    # 300 m from the side river, 350 m from the main river.
    assert one(rivers, 20.3, 0.35).river == 102


@pytest.mark.parametrize(("y", "sure"), [(0.9, "low"), (1.1, "middle"), (4.9, "middle"), (5.1, "high")])
def test_a_larger_river_near_by_makes_it_less_sure(rivers, y, sure):
    out = one(rivers, 20.02, y)
    assert (out.river, out.sure) == (103, sure)
    assert ("times larger" in out.why) == (sure != "high")


@pytest.mark.parametrize(("x", "sure"), [(1.9, "low"), (2.1, "high")])
def test_near_the_end_of_the_river_it_may_measure_the_sea(rivers, x, sure):
    out = one(rivers, x, 0.02)
    assert (out.river, out.sure) == (101, sure)
    assert ("end" in out.why) == (sure == "low")


def test_at_the_end_of_the_river_the_reason_says_no_more_than_that(rivers):
    # A brook of 8 km2 that ends 3 km from the main river.
    brook = LineString([at(15, 3)[::-1], at(5, 3)[::-1]])
    rivers.loc[rivers.HYRIV_ID == 20_000_106, "geometry"] = brook
    out = one(rivers, 5.5, 3.02)
    assert (out.river, out.sure) == (106, "low")
    assert out.why.endswith("the gauge may measure the sea or a larger river")


def test_an_area_that_fits_counts_at_the_end_of_the_river_too(rivers):
    assert one(rivers, 1, 0.02, area=10_000).sure == "high"


def test_a_very_small_stream_by_position_is_not_sure(rivers):
    assert one(rivers, -5, 60.02).sure == "low"


@pytest.mark.parametrize(
    ("x", "drains", "sure"), [(29.5, 15, "middle"), (20.8, 99, "middle"), (20.6, 101, "high")]
)
def test_by_position_the_size_at_the_exact_spot_counts(rivers, x, drains, sure):
    # 300 km2 drain to the lower end of this piece, but only a small part of that to its top.
    out = one(rivers, x, 100)
    assert (round(out.drains), out.sure) == (drains, sure)
    assert (f"only {drains} km²" in out.why) == (sure != "high")


@pytest.mark.parametrize(("x", "sure"), [(44, "low"), (26, "middle")])
def test_a_spot_that_drains_less_than_10_km2_is_never_more_than_low(rivers, x, sure):
    # This piece gets 6 km2 from above and drains 14 km2 at its lower end.
    rivers.loc[rivers.HYRIV_ID == 20_000_102, ["UPLAND_SKM", "CATCH_SKM"]] = 14.0, 8.0
    out = one(rivers, x, 0)
    assert (out.drains < 10, out.sure) == (sure == "low", sure)


# Gauges with the same river name

#: On the main river, below and above the place where the side river comes in.
MAIN = [(10, 0), (40, 0), (45, 0), (48, 0)]


def test_a_gauge_goes_to_the_river_of_its_namesakes(rivers):
    # Like Albury on the Murray: 300 m from the side river, 1.2 km from the river of its name.
    assert one(rivers, 20.3, 1.2).river == 103
    out = among(rivers, MAIN, 20.3, 1.2)
    assert (out.river, out.sure) == (102, "middle")
    assert out.km == pytest.approx(1.2, abs=0.01) and out.drains == pytest.approx(7_998, abs=1)
    assert "the name decided: 4 of 4 gauges nearby" in out.why and "1.2 km" in out.why


def test_a_gauge_at_the_mouth_of_a_side_river_goes_back_up_to_it(rivers):
    # Both rivers are near. By position alone the larger one wins.
    assert one(rivers, 20.3, 0.35).river == 102
    assert among(rivers, [(20, 10), (20, 14)], 20.3, 0.35).river == 103


def test_one_namesake_is_not_enough(rivers):
    assert among(rivers, MAIN[:2], 20.3, 0.7).river == 102
    out = among(rivers, MAIN[:1], 20.3, 0.7)
    assert out.river == 103 and "name" not in out.why


def test_half_of_the_namesakes_are_enough_but_not_fewer(rivers):
    elsewhere = [(20, 100), (22, 100), (24, 100)]
    assert among(rivers, MAIN[:2] + elsewhere[:2], 20.3, 1.05).river == 102
    assert among(rivers, MAIN[:2] + elsewhere, 20.3, 1.05).river == 103


def test_a_gauge_stays_when_one_namesake_agrees_with_its_river(rivers):
    assert among(rivers, [*MAIN, (20, 10)], 20.3, 1.2).river == 103


def test_namesakes_that_drain_far_more_or_less_do_not_count(rivers):
    # Everything upstream is linked to the main river, but a brook isn't the same river.
    rivers.loc[rivers.HYRIV_ID == 20_000_104, ["UPLAND_SKM", "CATCH_SKM"]] = 1_500.0
    assert among(rivers, [(52, 0), (54, 0), (56, 0), (58, 0)], 20.3, 1.2).river == 103


@pytest.mark.parametrize(("votes", "near", "far"), [(2, 1.05, 1.1), (4, 1.65, 1.7)])
def test_the_more_gauges_agree_the_further_away_their_river_may_be(rivers, votes, near, far):
    assert among(rivers, MAIN[:votes], 20.3, near).river == 102
    assert among(rivers, MAIN[:votes], 20.3, far).river == 103


def test_with_a_name_a_river_up_to_2_and_a_half_km_away_is_found(rivers):
    others = [(10, 0), (60, 0)]
    assert one(rivers, 40, 2.4).sure == "none"
    out = among(rivers, others, 40, 2.4)
    assert (out.river, out.sure) == (102, "middle")
    assert among(rivers, others, 40, 2.6).sure == "none"


@pytest.mark.parametrize(("x", "drains", "sure"), [(20.8, 99, "low"), (20.6, 101, "middle")])
def test_a_small_stream_that_the_name_chose_is_not_sure(rivers, x, drains, sure):
    out = among(rivers, [(10, 100), (5, 100)], x, 101.2)
    assert (round(out.drains), out.sure) == (drains, sure)
    assert "the name decided" in out.why


@pytest.mark.parametrize(
    ("y", "alone", "sure"), [(0.04, "high", "high"), (0.26, "middle", "high"), (0.51, "low", "middle")]
)
def test_when_the_names_agree_it_is_one_step_surer(rivers, y, alone, sure):
    assert one(rivers, 40, y).sure == alone
    out = among(rivers, [(10, 0), (60, 0)], 40, y)
    assert (out.river, out.sure) == (102, sure)
    assert "2 of 2 gauges nearby with this river name agree" in out.why


@pytest.mark.parametrize(
    ("y", "alone", "sure"), [(0.04, "high", "middle"), (0.3, "middle", "low"), (0.6, "low", "low")]
)
def test_when_no_name_agrees_it_is_one_step_less_sure(rivers, y, alone, sure):
    assert one(rivers, 15, 100 + y).sure == alone
    out = among(rivers, [(20, 25), (20, 15)], 15, 100 + y)
    assert (out.river, out.sure) == (107, sure)
    assert "none of 2 gauges nearby with this river name agrees" in out.why


def test_a_small_stream_goes_one_step_down_too_when_no_name_agrees(rivers):
    assert one(rivers, 20.8, 100.04).sure == "middle"
    out = among(rivers, [(20, 25), (20, 15)], 20.8, 100.04)
    assert (out.river, out.sure) == (107, "low")


def test_names_do_not_make_the_end_of_a_river_or_a_brook_sure(rivers):
    assert among(rivers, MAIN, 1.9, 0.02).sure == "low"
    assert among(rivers, [(10, 100), (5, 100)], 20.8, 100).sure == "middle"  # 99 km2
    rivers.loc[rivers.HYRIV_ID == 20_000_102, ["UPLAND_SKM", "CATCH_SKM"]] = 14.0, 8.0
    assert among(rivers, [(30, 0), (22, 0)], 44, 0).sure == "low"  # under 10 km2


def test_of_two_rivers_that_fit_the_name_the_larger_one_wins_if_both_are_near(rivers):
    # 1.15 km from the side river, 1.2 km from the main river.
    rivers.loc[rivers.HYRIV_ID == 20_000_103, ["UPLAND_SKM", "CATCH_SKM"]] = 4_000.0
    assert among(rivers, [(10, 0), (5, 0)], 21.15, 1.2).river == 102


def test_a_published_area_is_worth_more_than_the_names(rivers):
    rivers.loc[rivers.HYRIV_ID == 20_000_103, ["UPLAND_SKM", "CATCH_SKM"]] = 4_000.0
    assert among(rivers, MAIN[1:], 20.3, 1.2).river == 102
    out = among(rivers, MAIN[1:], 20.3, 1.2, area=4_000)
    assert (out.river, out.sure) == (103, "high") and "name" not in out.why


def test_a_gauge_whose_area_fits_no_river_is_not_asked(rivers):
    assert among(rivers, MAIN, 20.3, 1.2, others_area=90_000).river == 103


# What comes back


def test_the_drained_area_is_read_at_the_exact_spot(rivers):
    # A third of the way down a piece that adds 200 km2 to the 7,800 from above.
    assert one(rivers, 40, 0).drains == pytest.approx(7_800 + 200 / 3, abs=0.1)


@pytest.mark.parametrize(("x", "drains"), [(30, 10), (15, 155), (3, 271)])
def test_a_river_starts_where_10_km2_drain_to_it(rivers, x, drains):
    # The map leaves out everything smaller, so its first piece doesn't start from nothing.
    # This one runs from x = 30 to x = 0 and drains 300 km2 at its lower end.
    assert one(rivers, x, 100).drains == pytest.approx(drains, abs=0.1)


def test_a_first_piece_that_drains_less_than_10_km2(rivers):
    assert one(rivers, 0, 60).drains == one(rivers, -5, 60).drains == 8


def test_a_small_river_that_already_has_water_from_above(rivers):
    # 4 km2 drain into this piece from the one above. That is known, so nothing is assumed.
    rivers.loc[rivers.HYRIV_ID == 20_000_102, ["UPLAND_SKM", "CATCH_SKM"]] = 6.0, 2.0
    assert one(rivers, 45, 0).drains == pytest.approx(4 + 2 * 5 / 30, abs=0.01)


def test_the_reason_and_the_drained_area_name_the_same_number(rivers):
    small = rivers.UPLAND_SKM == 300
    rivers.loc[small, ["UPLAND_SKM", "CATCH_SKM"]] = 60.0
    out = one(rivers, 15, 100)
    assert out.drains == pytest.approx(35) and "only 35 km²" in out.why


def test_every_gauge_gets_an_answer_in_the_same_order(rivers):
    out = choose(rivers, [(40, -300), (40, 0.04), (20.02, 10), (40, 3)])
    assert list(out.sure) == ["none", "high", "high", "none"]
    assert list(out.index) == [0, 1, 2, 3]
    assert out.why.map(bool).all()
    assert "5 km" in out.why[0] and "1 km" in out.why[3]


def test_no_gauges_at_all(rivers):
    found = rv.near(rivers, np.array([]), np.array([]))
    nobody = names.namesakes(*[np.array([], dtype=object)] * 2, np.array([]), np.array([]))
    none, no = np.array([]), np.array([], dtype=bool)
    out = rv.choose(found, rivers, rv.number(rivers), none, no, nobody)
    assert isinstance(out, pd.DataFrame) and len(out) == 0
