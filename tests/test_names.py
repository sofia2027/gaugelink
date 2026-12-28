import numpy as np
import pytest
from conftest import at

from gaugelink import names


def read(river="", station=""):
    return names.read(np.array([river], dtype=object), np.array([station], dtype=object))[0]


# Reading the name of the river


@pytest.mark.parametrize(
    ("station", "river"),
    [
        ("MURRAY @ ALBURY", "murray"),
        ("DARLING@LOUTH", "darling"),
        ("River Murray upstream Renmark (AMTD 570.6km)", "murray"),
        ("HUON RIVER U/S SANDFLY CK", "huon"),
        ("BULLATALE U/S EDWARD", "bullatale"),
        ("Burdekin_R Clare B", "burdekin"),
        ("M/BIDGEE @ GLENDALE", "m bidgee"),
        ("Wynnum_Ck Wynnum", "wynnum creek"),
        ("Sister Grove Ck nr Princeton, TX", "sister grove creek"),
        ("BEAVER CREEK AT CUMBERLAND, NC", "beaver creek"),
        ("BOISE RIVER NORTH CHANNEL NR EAGLE ID", "boise"),
        ("COSTILLA CR BEL DIV AT COSTILLA, NM", "costilla creek"),
        ("TUNNEL CREEK AT MONTICELLO", "tunnel creek"),
        ("RIO COPIAPÓ EN PUENTE POTRERO SECO", "copiapo"),
        ("L'Ouanne à Charny", "ouanne"),
        ("La Boralde Flaujaguèse au Cayrol [Bonneval]", "boralde flaujaguese"),
    ],
)
def test_the_river_is_read_from_the_name_of_the_gauge(station, river):
    assert read(station=station) == river


@pytest.mark.parametrize(
    "station",
    [
        "",
        "@",
        "Old Theda",
        "Lake Lucy",
        "Barcoo_Retreat",
        "Maastricht, Servaasbrug",
        "Aforament - Torelló",
        "O.A.C. FARM GAUGE NO. 5 AT GUELPH",
    ],
)
def test_a_name_without_a_river_in_it_says_nothing(station):
    assert read(station=station) == ""


@pytest.mark.parametrize(
    "station",
    [
        "Adelaide River Tributary - North",
        "GREEN RIVER TRIB NR NEW HRADEC, ND",
        "ATIGUN R TR NR PUMP STATION 4 AK",
        "BREWERY CR TRB-DOWNSTREAM SITE-NR MINERAL POINT,WI",
    ],
)
def test_a_tributary_is_not_the_river_it_is_named_after(station):
    assert read(station=station) == ""


@pytest.mark.parametrize(
    "station",
    [
        "HIGHWOOD RIVER DIVERSION CANAL",
        "MOHAWK RIVER DIVERSION AT CRESCENT DAM NY",
        "SNOW C DIV NR WHITE WATER CA",
        "Little River Ditch 1 near Kennett, MO",
    ],
)
def test_a_canal_is_not_the_river_it_takes_its_water_from(station):
    assert read(station=station) == ""


@pytest.mark.parametrize(
    ("column", "river"),
    [
        ("River Medway", "medway"),
        ("le Cher", "cher"),
        ("RIO PARAÍBA DO SUL", "paraiba sul"),
        ("Rhein (Oberwasser)", "rhein"),
        ("Rhein, Grundwasser", ""),
        ("PO", "po"),
        ("Лом", "лом"),
        ("  ", ""),
        ("unknown", ""),
    ],
)
def test_a_column_with_the_river_is_read_as_it_is(column, river):
    assert read(river=column) == river


def test_the_column_with_the_river_comes_before_the_name_of_the_gauge():
    assert read("Goulburn", "BROKEN @ MOOROOPNA") == "goulburn"
    assert read("", "BROKEN @ MOOROOPNA") == "broken"


@pytest.mark.parametrize("canal", ["TELTOWKANAL", "Canal du Midi", "Twenthekanaal"])
def test_canals_say_nothing_because_the_river_map_leaves_them_out(canal):
    assert read(river=canal) == read(station=f"{canal} @ LOCK 3") == ""


# Finding gauges with the same river name


def namesakes(places, river=None, ids=None):
    """Pairs of rows, for gauges at (x, y) in km. They are all on "murray" if nothing is said."""
    lat, lon = map(np.array, zip(*(at(*p) for p in places)))
    river = np.array(river or ["murray"] * len(places), dtype=object)
    ids = np.array(ids or [f"g{i}" for i in range(len(places))], dtype=object)
    return sorted(zip(*(rows.tolist() for rows in names.namesakes(river, ids, lat, lon))))


def test_gauges_on_a_river_of_the_same_name_are_namesakes():
    found = namesakes([(0, 0), (10, 0), (20, 0), (30, 0)], ["murray", "darling", "murray", ""])
    assert found == [(0, 2), (2, 0)]


def test_gauges_without_a_river_name_are_no_namesakes():
    assert namesakes([(0, 0), (10, 0)], ["", ""]) == []


@pytest.mark.parametrize(("km", "count"), [(0, 0), (0.9, 0), (1.1, 2), (99, 2), (101, 0)])
def test_namesakes_are_1_to_100_km_away(km, count):
    assert len(namesakes([(0, 0), (km, 0)])) == count


def test_only_the_six_closest_are_asked():
    row = [(x, 0) for x in (0, 2, 4, 6, 8, 10, 12, 14, 16)]
    assert [other for gauge, other in namesakes(row) if gauge == 0] == [1, 2, 3, 4, 5, 6]


def test_of_two_at_the_same_distance_the_id_decides():
    places = [(0, 0), *((x, 0) for x in (2, 3, 4, 5, 6)), (-10, 0), (10, 0)]
    first = namesakes(places, ids=["me", "a", "b", "c", "d", "e", "x", "y"])
    second = namesakes(places, ids=["me", "a", "b", "c", "d", "e", "y", "x"])
    assert (0, 6) in first and (0, 7) not in first
    assert (0, 7) in second and (0, 6) not in second


def test_a_gauge_without_a_position_is_left_out():
    river, ids = np.array(["murray"] * 3, dtype=object), np.array(["a", "b", "c"], dtype=object)
    gauge, other = names.namesakes(river, ids, np.array([0, 0.1, np.nan]), np.array([0, 0, np.nan]))
    assert sorted(zip(gauge.tolist(), other.tolist())) == [(0, 1), (1, 0)]
