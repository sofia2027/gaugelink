import geopandas as gpd
import pandas as pd
import pytest
from conftest import at

import gaugelink as gl
from gaugelink.tables import NEW


def table(*gauges, index=None, **columns):
    """Gauges given as (id, agency, x, y) or (id, agency, x, y, area), in km."""
    rows = [(*g, None)[:5] for g in gauges]
    places = [at(x, y) if x is not None else (None, None) for _, _, x, y, _ in rows]
    return pd.DataFrame(
        {
            "station_id": [r[0] for r in rows],
            "agency": [r[1] for r in rows],
            "latitude": pd.Series([p[0] for p in places], dtype=float),
            "longitude": pd.Series([p[1] for p in places], dtype=float),
            "area_km2": pd.Series([r[4] for r in rows], dtype=float),
            **columns,
        }
    ).set_axis(range(len(rows)) if index is None else index)


def one(*gauge):
    return gl.place(table(gauge)).iloc[0]


def test_a_gauge_gets_the_river_it_stands_on(maps):
    placed = one("a", "x", 40, 0.04, 7_900)
    assert placed.gauge == placed.site == "x:a"
    assert placed.river_id == 20_000_102
    assert (placed.river_lat, placed.river_lon) == pytest.approx(at(40, 0), abs=1e-6)
    assert placed.km_to_river == pytest.approx(0.04, abs=0.001)
    assert placed.km_to_mouth == pytest.approx(40, abs=0.01)
    assert (placed.drains_km2, placed.drains_from) == (7_900, "agency")
    assert placed.sure == "high" and "published area fits" in placed.why
    assert placed.branch_first < placed.branch_last


def test_your_own_columns_and_rows_stay_as_they_are(maps):
    mine = table(("b", "x", 40, 0), ("a", "x", 10, 0), index=["r2", "r1"], note=["yes", "no"])
    placed = gl.place(mine)
    pd.testing.assert_frame_equal(pd.DataFrame(placed[mine.columns]), mine)
    assert list(placed.columns) == [*mine.columns, *NEW, "geometry"]


def test_repeated_row_labels_do_no_harm(maps):
    placed = gl.place(table(("a", "x", 40, 0), ("b", "x", 10, 0), index=[7, 7]))
    assert list(placed.river_id) == [20_000_102, 20_000_101]
    assert list(placed.index) == [7, 7]


def test_the_points_are_the_gauges_own_positions(maps):
    placed = gl.place(table(("a", "x", 40, 0.2), ("b", "x", None, None)))
    assert isinstance(placed, gpd.GeoDataFrame) and placed.crs == "EPSG:4326"
    assert (placed.geometry[0].y, placed.geometry[0].x) == pytest.approx(at(40, 0.2))
    assert placed.geometry[1] is None


def test_a_map_layer_keeps_its_own_shapes(maps):
    mine = gpd.GeoDataFrame({"id": ["a"]}, geometry=gpd.points_from_xy(*[[v] for v in at(40, 0)[::-1]]))
    mine = mine.set_crs(4326).to_crs(3857)
    placed = gl.place(mine)
    assert placed.crs == mine.crs and placed.geometry[0].equals(mine.geometry[0])
    assert placed.river_id[0] == 20_000_102


def test_a_gauge_without_an_area_takes_its_twins(maps):
    placed = gl.place(table(("a", "x", 40, 0.04), ("a", "y", 40, 0.05, 7_900)))
    assert list(placed.site) == ["x:a", "x:a"]
    assert list(placed.drains_km2) == [7_900, 7_900]
    assert list(placed.drains_from) == ["twin", "agency"]
    assert "twin" in placed.why[0]


def test_without_any_area_the_river_map_tells(maps):
    placed = one("a", "x", 40, 0)
    assert placed.drains_km2 == pytest.approx(7_800 + 200 / 3, abs=0.1)
    assert placed.drains_from == "river map"


def murray(**columns):
    """A gauge 300 m from a side river and 1.05 km from its own river, and two more on that."""
    return table(("a", "x", 20.3, 1.05), ("b", "x", 10, 0), ("c", "x", 40, 0), **columns)


@pytest.mark.parametrize(
    "columns",
    [
        {"name": ["MURRAY @ ALBURY", "MURRAY @ COROWA", "MURRAY @ JINGELLIC"]},
        {"river": "Murray"},
        {"river": ["Murray", None, None], "name": ["Albury", "Murray River at Corowa", "MURRAY @ JINGELLIC"]},
    ],
)
def test_the_name_of_the_river_helps_to_find_it(maps, columns):
    assert gl.place(murray()).river_id[0] == 20_000_103
    placed = gl.place(murray(**columns))
    assert list(placed.river_id) == [20_000_102, 20_000_101, 20_000_102]
    assert (placed.sure[0], placed.drains_from[0]) == ("middle", "river map")
    assert "the name decided" in placed.why[0]
    assert gl.links(placed).set_index("gauge").next_site["x:a"] == "x:b"


def test_with_names_the_order_of_the_rows_makes_no_difference(maps):
    mine = murray(river="Murray")
    placed, turned = gl.place(mine), gl.place(mine[::-1])
    pd.testing.assert_frame_equal(pd.DataFrame(turned[::-1]), pd.DataFrame(placed))


def test_namesakes_are_looked_for_on_the_same_river_map(maps):
    mine = murray(river="Murray")
    mine.loc[1:, "longitude"] += 40  # the same places, but in "asia"
    assert gl.place(mine).river_id[0] == 20_000_103


def test_a_gauge_that_finds_no_river_keeps_its_row(maps):
    placed = gl.place(table(("a", "x", 40, 0.04, 90_000), ("b", "x", 40, 20), ("c", "x", 40, 0)))
    assert list(placed.sure) == ["none", "none", "high"]
    river = ["river_id", "river_lat", "river_lon", "km_to_river", "km_to_mouth"]
    assert placed.iloc[:2][[*river, "branch_first", "branch_last"]].isna().all(axis=None)
    assert (placed.drains_km2[0], placed.drains_from[0]) == (90_000, "agency")
    assert pd.isna(placed.drains_km2[1]) and pd.isna(placed.drains_from[1])
    assert "90,000 km²" in placed.why[0] and "no river" in placed.why[1]


def test_ids_of_rivers_stay_whole_numbers_next_to_gaps(maps):
    placed = gl.place(table(("a", "x", 40, 0), ("b", "x", 40, 20)))
    for column in ("river_id", "branch_first", "branch_last"):
        assert placed[column].dtype == "Int64"


def test_what_is_wrong_with_a_row_is_said_in_that_row(maps):
    mine = table(("a", "x", None, None), ("b", "x", -300, 0), ("c", "x", 40, 0, 9999), ("d", "x", None, None, -5))
    placed = gl.place(mine)
    assert list(placed.sure) == ["none", "none", "high", "none"]
    assert placed.why[0] == "no position given"
    assert "map" in placed.why[1]
    assert "9999" in placed.why[2] and "no published area" not in placed.why[2]
    assert "no position" in placed.why[3] and "-5" in placed.why[3]


def test_two_regions_never_share_branch_numbers(maps):
    lat, lon = at(1, 0)
    mine = table(("a", "x", 2.5, 0), ("b", "x", 2.5, 0))
    mine.loc[1, "longitude"] += 40
    placed = gl.place(mine)
    assert list(placed.river_id) == [20_000_101, 40_000_101]
    assert placed.branch_last[0] <= placed.branch_first[1]


def test_only_the_river_maps_that_are_needed_are_read(maps):
    gl.place(table(("a", "x", 40, 0), ("b", "x", 10, 0)))
    assert maps == ["europe"]


def test_a_region_you_name_is_the_only_one_used(maps):
    placed = gl.place(table(("a", "x", 40, 0)), region="Asia")
    assert maps == ["asia"]
    assert placed.sure[0] == "none" and "no river within 5 km" in placed.why[0]


@pytest.mark.parametrize("region", ["atlantis", "", ["europe", "asia"]])
def test_a_region_that_does_not_exist_is_explained(maps, region):
    with pytest.raises(ValueError, match="north_america"):
        gl.place(table(("a", "x", 40, 0)), region=region)


def test_placing_a_placed_table_again_changes_nothing(maps):
    placed = gl.place(table(("a", "x", 40, 0.04, 7_900), ("b", "x", 40, 20), ("c", "y", 40, 0)))
    pd.testing.assert_frame_equal(gl.place(placed), placed)


def test_an_empty_table_gives_all_columns(maps):
    placed = gl.place(table())
    assert len(placed) == 0 and set(NEW) <= set(placed.columns)
    assert placed.crs == "EPSG:4326"


def test_a_csv_file_and_a_polars_table_give_the_same(maps, tmp_path):
    polars = pytest.importorskip("polars")
    mine = table(("a", "x", 40, 0.04, 7_900), ("b", "x", 10, 0))
    mine.to_csv(tmp_path / "gauges.csv", index=False)
    from_file = gl.place(tmp_path / "gauges.csv")
    from_polars = gl.place(polars.DataFrame(mine.to_dict("list")))
    assert list(from_file.river_id) == list(from_polars.river_id) == [20_000_102, 20_000_101]
