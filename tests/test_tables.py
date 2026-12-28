import sys

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest

from gaugelink import tables


def gauges(**columns):
    """Two gauges on the Rhine, plus or instead whatever the test is about."""
    table = {
        "station_id": ["2473", "2289"],
        "latitude": [47.38, 47.56],
        "longitude": [9.64, 7.62],
    }
    table.update(columns)
    return pd.DataFrame({k: v for k, v in table.items() if v is not None})


def test_the_columns_of_rivretrieve_are_understood():
    read = tables.read(
        gauges(
            provider_id="ch_foen",
            station_name=["Diepoldsau", "Basel"],
            water_body_name="Rhein",
            crs="EPSG:4326",
            drainage_area_km2=[6299.0, None],
        )
    )
    assert list(read.ids) == ["ch_foen:2473", "ch_foen:2289"]
    assert list(read.agency) == ["ch_foen", "ch_foen"]
    assert list(read.name) == ["Diepoldsau", "Basel"]
    assert list(read.river) == ["rhein", "rhein"]
    assert list(read.lat) == [47.38, 47.56]
    assert list(read.lon) == [9.64, 7.62]
    assert read.area[0] == 6299 and np.isnan(read.area[1])


def test_other_names_work_in_upper_and_lower_case():
    table = pd.DataFrame(
        {"ID": ["a"], "Agency": ["x"], "Lat": [1.0], "LNG": [2.0], " Name ": ["N"], "Area_km2": [5]}
    )
    read = tables.read(table)
    assert (read.ids[0], read.name[0]) == ("x:a", "N")
    assert (read.lat[0], read.lon[0], read.area[0]) == (1, 2, 5)


@pytest.mark.parametrize("column", ["water_body_name", "river", "River_Name"])
def test_the_river_can_have_its_own_column(column):
    read = tables.read(gauges(**{column: ["Rhein", None]}, name=["Diepoldsau", "Aare at Brugg"]))
    assert list(read.river) == ["rhein", "aare"]


def test_a_table_without_names_has_no_rivers():
    assert list(tables.read(gauges()).river) == ["", ""]


def test_station_id_wins_over_a_column_called_id():
    read = tables.read(gauges(id=[1, 2]))
    assert list(read.ids) == ["2473", "2289"]


def test_a_csv_file_keeps_the_zeros_in_front_of_an_id(tmp_path):
    path = tmp_path / "gauges.csv"
    path.write_text("station_id,lat,lon\n05114000,48.99,-101.96\n", encoding="utf-8")
    assert list(tables.read(path).ids) == ["05114000"]
    assert list(tables.read(str(path)).ids) == ["05114000"]


def test_number_ids_get_no_decimal_point():
    assert list(tables.read(gauges(station_id=[2473.0, 2289.0])).ids) == ["2473", "2289"]
    assert list(tables.read(gauges(station_id=[2473, 2289])).ids) == ["2473", "2289"]


def test_polars_tables_work_without_pyarrow(monkeypatch):
    polars = pytest.importorskip("polars")
    monkeypatch.setitem(sys.modules, "pyarrow", None)  # makes "import pyarrow" fail
    table = polars.DataFrame(
        {"station_id": ["a", "b"], "latitude": [1.0, None], "longitude": [2.0, 3.0]}
    )
    read = tables.read(table)
    assert list(read.ids) == ["a", "b"]
    assert read.lat[0] == 1 and np.isnan(read.lat[1])


def test_a_map_layer_without_position_columns_uses_its_points():
    points = gpd.points_from_xy([9.64, 7.62], [47.38, 47.56], crs="EPSG:4326").to_crs(3857)
    layer = gpd.GeoDataFrame({"station_id": ["2473", "2289"]}, geometry=points)
    read = tables.read(layer)
    assert read.lat == pytest.approx([47.38, 47.56])
    assert read.lon == pytest.approx([9.64, 7.62])


def test_a_map_layer_must_hold_points():
    layer = gpd.GeoDataFrame({"id": ["a"]}, geometry=gpd.points_from_xy([1], [1]).buffer(1))
    with pytest.raises(ValueError, match="points"):
        tables.read(layer)


def test_an_agency_missing_in_one_row_leaves_the_plain_id():
    assert list(tables.read(gauges(agency=["x", None])).ids) == ["x:2473", "2289"]


def test_a_gauge_column_is_the_id_as_it_is():
    read = tables.read(gauges(gauge=["mine 1", "mine 2"], provider_id="ch_foen"))
    assert list(read.ids) == ["mine 1", "mine 2"]


@pytest.mark.parametrize("missing", ["station_id", "latitude", "longitude"])
def test_a_missing_column_is_explained(missing):
    with pytest.raises(ValueError) as error:
        tables.read(gauges(**{missing: None, "extra": 1}))
    assert missing in str(error.value) and "extra" in str(error.value)


def test_ids_that_appear_twice_are_named():
    with pytest.raises(ValueError, match="2473"):
        tables.read(gauges(station_id=["2473", "2473"]))


def test_the_same_station_number_at_two_agencies_is_fine():
    read = tables.read(gauges(station_id=["1", "1"], agency=["x", "y"]))
    assert list(read.ids) == ["x:1", "y:1"]


@pytest.mark.parametrize("empty", [None, "", "  ", float("nan")])
def test_a_gauge_without_an_id_is_an_error(empty):
    with pytest.raises(ValueError, match="no id"):
        tables.read(gauges(station_id=["2473", empty]))


@pytest.mark.parametrize("column", ["site", "why", "branch_last", "geometry"])
def test_an_own_column_with_a_name_place_needs_is_an_error(column):
    with pytest.raises(ValueError, match=column):
        tables.read(gauges(**{column: "mine"}))


def test_two_columns_with_one_name_are_explained():
    table = pd.concat([gauges(), gauges()[["latitude"]]], axis=1)
    with pytest.raises(ValueError, match="two columns called 'latitude'"):
        tables.read(table)


def test_a_table_that_was_placed_before_loses_its_old_results():
    old = gauges(gauge=["x:1", "x:2"], sure="high", branch_first=1.0, geometry="POINT (1 2)")
    read = tables.read(old)
    assert list(read.ids) == ["x:1", "x:2"]
    assert not {"sure", "branch_first", "geometry"} & set(read.frame.columns)


@pytest.mark.parametrize(
    ("latitude", "reason"),
    [(None, "no position"), ("46,68", "46,68"), (95.0, "Earth"), (float("inf"), "Earth")],
)
def test_a_position_that_cannot_be_used_only_affects_its_own_row(latitude, reason):
    read = tables.read(gauges(latitude=pd.Series([latitude, "47.56"], dtype=object)))
    assert reason in read.problem[0]
    assert np.isnan(read.lat[0]) and np.isnan(read.lon[0])
    assert read.problem[1] == "" and read.lat[1] == 47.56


def test_east_and_west_run_to_180():
    read = tables.read(gauges(longitude=[180.0, 180.5]))
    assert read.problem[0] == "" and "Earth" in read.problem[1]


@pytest.mark.parametrize("area", [-999, 9999, 99.99, 88888.88, 99999.99, 7_000_001, "n/a"])
def test_areas_that_cannot_be_true_are_ignored_and_said_so(area):
    read = tables.read(gauges(drainage_area_km2=pd.Series([area, 34], dtype=object)))
    assert np.isnan(read.area[0]) and "ignored" in read.note[0]
    assert read.area[1] == 34 and read.note[1] == ""


@pytest.mark.parametrize("area", [0, None, float("nan"), ""])
def test_an_area_that_was_never_given_needs_no_remark(area):
    read = tables.read(gauges(drainage_area_km2=pd.Series([area, 34], dtype=object)))
    assert np.isnan(read.area[0]) and read.note[0] == ""


@pytest.mark.parametrize("area", [99.9, 999, 9998, 8888.5, 34])
def test_ordinary_areas_are_kept(area):
    assert tables.read(gauges(drainage_area_km2=[area, 34])).area[0] == area


def test_an_empty_table_is_fine():
    read = tables.read(gauges().iloc[:0])
    assert len(read.ids) == len(read.lat) == len(read.area) == 0


def test_the_table_you_give_is_not_changed():
    table = gauges(branch_first=1, sure="high")
    before = table.copy()
    tables.read(table)
    pd.testing.assert_frame_equal(table, before)


def test_something_that_is_no_table_is_explained():
    with pytest.raises(TypeError, match="table"):
        tables.read([1, 2, 3])


@pytest.mark.parametrize("latitude", ["47,383163", "47.383163"])
def test_a_csv_with_semicolons_as_excel_saves_it_in_much_of_europe(tmp_path, latitude):
    path = tmp_path / "gauges.csv"
    path.write_text(f"station_id;latitude;longitude;area_km2\n0247;{latitude};9,64124;6299,5\n")
    gauges = tables.read(path)
    assert list(gauges.ids) == ["0247"]
    assert (gauges.lat[0], gauges.lon[0], gauges.area[0]) == (47.383163, 9.64124, 6299.5)


def test_a_csv_that_excel_saved_as_utf8(tmp_path):
    path = tmp_path / "gauges.csv"
    path.write_text("station_id,station_name,lat,lon\n1,Köln,50.9,6.9\n", encoding="utf-8-sig")
    assert list(tables.read(path).name) == ["Köln"]


def test_a_csv_in_another_encoding_says_how_to_save_it(tmp_path):
    path = tmp_path / "gauges.csv"
    path.write_text("station_id;station_name;lat;lon\n1;Köln;50,9;6,9\n", encoding="cp1252")
    with pytest.raises(ValueError, match="CSV UTF-8"):
        tables.read(path)
