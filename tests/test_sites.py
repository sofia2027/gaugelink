import numpy as np
import pytest
from conftest import at

from gaugelink import sites


def group(*gauges):
    """Sites of gauges given as (id, agency, name, x, y) or (id, agency, name, x, y, area)."""
    ids, agency, name, x, y, *area = zip(*((*g, np.nan)[:6] for g in gauges))
    lat, lon = map(np.array, zip(*(at(*p) for p in zip(x, y))))
    ids, agency, name = (np.array(v, dtype=object) for v in (ids, agency, name))
    return list(sites.group(ids, agency, name, lat, lon, np.array(area[0], dtype=float)))


def are_one(a, b):
    return len(set(group(("a", "x", *a), ("b", "y", *b)))) == 1


def test_two_agencies_at_the_same_spot_are_one_site():
    assert are_one(("Upper weir", 0, 0), ("Kilometre 12", 0, 0.09))


@pytest.mark.parametrize(
    ("names", "km", "same"),
    [
        (("Basel, Rheinhalle", "BASEL-RHEINHALLE"), 0.95, True),
        (("Basel, Rheinhalle", "BASEL-RHEINHALLE"), 1.05, False),
        (("Upper weir", "Kilometre 12"), 0.11, False),
        (("Köln", "KOLN"), 0.8, True),
        (("Pegel Nord", "Pegel West"), 0.8, False),  # "Pegel" is German for gauge
        (("Le Rhin à Bâle", "Le Lac à Zoug"), 0.8, False),  # "Le" and "à" are too short
        (("", ""), 0.8, False),
    ],
)
def test_further_apart_the_names_must_share_a_word(names, km, same):
    assert are_one((names[0], 0, 0), (names[1], 0, km)) == same


@pytest.mark.parametrize(("area", "km", "same"), [(104, 0.4, True), (106, 0.4, False), (104, 0.6, False)])
def test_or_the_published_areas_must_agree(area, km, same):
    assert are_one(("Upper weir", 0, 0, 100), ("Kilometre 12", 0, km, area)) == same


def test_two_gauges_of_one_agency_are_never_one_site():
    assert group(("a", "x", "Basel", 0, 0), ("b", "x", "Basel", 0, 0)) == ["a", "b"]


def test_the_better_name_wins_over_a_few_metres():
    found = group(
        ("a", "x", "Basel, Rheinhalle", 0, 0),
        ("b", "y", "Basel, Klingental", 0, 0.02),
        ("c", "y", "Basel, Rheinhalle", 0, 0.06),
    )
    assert found == ["a", "b", "a"]


def test_three_agencies_can_share_one_site():
    found = group(
        ("c", "x", "", 0, 0),
        ("b", "y", "", 0, 0.08),
        ("a", "z", "", 0, 0.16),
        ("d", "x", "", 0, 0.25),  # further away, and its agency has a listing there already
    )
    assert found == ["a", "a", "a", "d"]


def test_the_order_of_the_rows_makes_no_difference():
    # Two agencies with two gauges each, all at one spot and with the same name.
    rows = [("x:1", "x"), ("y:2", "y"), ("y:1", "y"), ("x:2", "x")]
    for order in ([0, 1, 2, 3], [3, 1, 0, 2], [2, 3, 1, 0]):
        found = group(*((*rows[i], "Basel", 0, 0) for i in order))
        assert dict(zip([rows[i][0] for i in order], found)) == {
            "x:1": "x:1", "y:1": "x:1", "x:2": "x:2", "y:2": "x:2",
        }  # fmt: skip


def test_without_an_agency_or_a_position_a_gauge_stands_alone():
    found = group(
        ("a", "x", "Basel", 0, 0),
        ("b", "", "Basel", 0, 0),
        ("c", "y", "Basel", np.nan, np.nan),
        ("d", "", "Basel", 0, 0),
    )
    assert found == ["a", "b", "c", "d"]


def test_1_km_is_1_km_in_the_far_north_too():
    degree = 111.195 * np.cos(np.radians(70))
    text = np.array(["a", "b", "c"], dtype=object)
    agency, name = np.array(["x", "y", "z"], dtype=object), np.array(["Tana"] * 3, dtype=object)
    lon = np.array([0.0, 0.9, -1.1]) / degree
    found = sites.group(text, agency, name, np.full(3, 70.0), lon, np.full(3, np.nan))
    assert list(found) == ["a", "a", "c"]


def test_a_listing_without_an_area_borrows_its_twins():
    site = np.array(["a", "a", "a", "b", "c", "c"], dtype=object)
    area = np.array([np.nan, 100, 110, np.nan, 7, 9])
    shared = sites.share(site, area)
    np.testing.assert_array_equal(shared, [105, 100, 110, np.nan, 7, 9])


def test_no_gauges_at_all():
    empty = np.array([], dtype=object)
    nothing = np.array([], dtype=float)
    assert len(sites.group(empty, empty, empty, nothing, nothing, nothing)) == 0
