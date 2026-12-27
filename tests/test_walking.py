import numpy as np
import pandas as pd
import pytest
from conftest import at

import gaugelink as gl


#          id, agency, name, x, y in km (see conftest for the river)
GAUGES = [
    ("mouth", "x", "Harbour", 5, 0),
    ("low", "x", "Lower bridge", 10, 0),
    ("mid", "x", "Middle bridge", 40, 0),
    ("mid", "y", "Middle bridge", 40, 0.05),
    ("top", "x", "Upper bridge", 80, 0),
    ("side", "y", "Side valley", 20, 15),
    ("south", "x", "Southern valley", 50, -20),
    ("lost", "x", "In the hills", 40, 20),
    ("alone", "x", "Another river", 15, 100),
]


def table(gauges=GAUGES):
    lat, lon = zip(*(at(x, y) for *_, x, y in gauges))
    return pd.DataFrame(
        {
            "provider_id": [g[1] for g in gauges],
            "station_id": [g[0] for g in gauges],
            "station_name": [g[2] for g in gauges],
            "latitude": lat,
            "longitude": lon,
        }
    )


@pytest.fixture
def placed(maps):
    return gl.place(table())


# Down the river


def test_downstream_gives_the_gauges_down_the_river_with_their_distance(placed):
    down = gl.downstream(placed, "x:top")
    assert list(down.gauge) == ["x:mid", "y:mid", "x:low", "x:mouth"]
    assert list(down.km) == pytest.approx([40, 40, 70, 75], abs=0.01)
    assert list(down.columns) == ["km", "gauge", "name", "agency", "site", "drains_km2", "sure", "branch"]
    first = down.iloc[0]
    assert (first["name"], first.agency, first.site, first.sure) == ("Middle bridge", "x", "x:mid", "high")
    assert first.drains_km2 == pytest.approx(7_866.7)


def test_the_last_gauge_has_nothing_downstream(placed):
    down = gl.downstream(placed, "x:mouth")
    assert len(down) == 0 and "km" in down


def test_your_own_site_is_left_out(placed):
    assert list(gl.downstream(placed, "x:mid").gauge) == ["x:low", "x:mouth"]
    assert "y:mid" not in list(gl.upstream(placed, "x:mid").gauge)


# Up the river


def test_upstream_gives_all_branches_nearest_first(placed):
    up = gl.upstream(placed, "x:low")
    assert list(up.gauge) == ["y:side", "x:mid", "y:mid", "x:south", "x:top"]
    assert list(up.km) == pytest.approx([25, 30, 30, 60, 70], abs=0.01)


def test_direct_means_no_other_gauge_in_between(placed):
    up = gl.upstream(placed, "x:low").set_index("gauge")
    assert list(up.index[up.direct]) == ["y:side", "x:mid", "y:mid"]
    assert up.direct.dtype == bool


def test_up_and_down_agree_for_every_pair(placed):
    found = placed.gauge[placed.sure != "none"]
    ups = {(a, b, km) for b in found for a, km in gl.upstream(placed, b)[["gauge", "km"]].values}
    downs = {(a, b, km) for a in found for b, km in gl.downstream(placed, a)[["gauge", "km"]].values}
    assert ups == downs and len(ups) == 15


# Links


def test_links_names_the_next_gauge_of_every_gauge(placed):
    links = gl.links(placed).set_index("gauge")
    assert list(links.columns) == ["site", "next_site", "km", "branch"]
    want = {
        "x:mouth": None,
        "x:low": "x:mouth",
        "x:mid": "x:low",
        "y:mid": "x:low",
        "x:top": "x:mid",
        "y:side": "x:low",
        "x:south": "x:mid",
        "x:alone": None,
    }
    assert {g: s if isinstance(s, str) else None for g, s in links.next_site.items()} == want
    assert links.km["y:side"] == pytest.approx(25, abs=0.01)
    assert np.isnan(links.km["x:mouth"])


def test_gauges_at_one_spot_follow_each_other_only_once(maps):
    # Three entries of one agency at the same place are three sites, 0 km apart.
    spot = [(i, "x", "", 40, 0) for i in "abc"]
    links = gl.links(gl.place(table([*spot, ("low", "x", "", 10, 0)]))).set_index("gauge")
    assert list(links.next_site[["x:a", "x:b", "x:c"]]) == ["x:b", "x:c", "x:low"]
    assert list(links.km[["x:a", "x:b"]]) == [0, 0]


def test_following_the_links_always_ends(maps):
    # "Mill" lies between two listings of "Weir", 20 m from each.
    gauges = [("a", "x", "Weir", 40, 0), ("b", "x", "Mill", 39.98, 0), ("d", "y", "Weir", 39.96, 0)]
    links = gl.links(gl.place(table([*gauges, ("low", "x", "", 10, 0)]))).set_index("gauge")
    assert list(links.site) == ["x:a", "x:b", "x:a", "x:low"]
    assert list(links.next_site[["x:a", "x:b", "y:d"]]) == ["x:b", "x:low", "x:b"]


def test_listings_of_one_gauge_share_the_place_of_the_surest(maps):
    gauges = [("a", "x", "Weir", 40, 0.6), ("b", "y", "Weir", 40.5, 0), ("low", "x", "", 10, 0)]
    placed = gl.place(table(gauges))
    assert list(placed.sure[:2]) == ["low", "high"] and placed.site[1] == "x:a"
    assert list(gl.links(placed).km[:2]) == pytest.approx([30.5, 30.5], abs=0.01)
    assert gl.downstream(placed, "x:a").km[0] == pytest.approx(30.5, abs=0.01)
    assert list(gl.upstream(placed, "x:low").km) == pytest.approx([30.5, 30.5], abs=0.01)


# Twins


def test_twins_lists_both_listings(placed):
    twins = gl.twins(placed)
    assert list(twins.columns) == [
        "site", "gauge_a", "gauge_b", "name_a", "name_b", "agency_a", "agency_b", "metres_apart",
    ]  # fmt: skip
    assert len(twins) == 1
    pair = twins.iloc[0]
    assert (pair.site, pair.gauge_a, pair.gauge_b) == ("x:mid", "x:mid", "y:mid")
    assert (pair.name_a, pair.agency_b) == ("Middle bridge", "y")
    assert pair.metres_apart == 50


def test_three_agencies_make_three_pairs(maps):
    spot = [("a", agency, "", 40, 0) for agency in "xyz"]
    twins = gl.twins(gl.place(table(spot)))
    assert list(zip(twins.gauge_a, twins.gauge_b)) == [("x:a", "y:a"), ("x:a", "z:a"), ("y:a", "z:a")]


def test_no_twins_gives_an_empty_table(maps):
    twins = gl.twins(gl.place(table([("a", "x", "", 40, 0)])))
    assert len(twins) == 0 and "metres_apart" in twins


# What the table may look like


def answers(placed):
    return [
        gl.downstream(placed, "x:top"),
        gl.upstream(placed, "x:low"),
        gl.links(placed),
        gl.twins(placed),
    ]


def test_a_saved_and_reopened_table_gives_the_same_answers(placed, tmp_path):
    placed.to_csv(tmp_path / "placed.csv", index=False)
    reopened = pd.read_csv(tmp_path / "placed.csv")
    for before, after in zip(answers(placed), answers(reopened)):
        pd.testing.assert_frame_equal(before, after, check_dtype=False)


def test_the_name_of_a_saved_file_works_too(maps, tmp_path):
    numbers = table([("05114000", None, "", 40, 0), ("05114100", None, "", 10, 0)])
    gl.place(numbers).to_csv(tmp_path / "placed.csv", index=False)
    links = gl.links(tmp_path / "placed.csv")
    assert list(links.site) == ["05114000", "05114100"] and links.next_site[0] == "05114100"


def test_twins_without_positions_have_no_distance(placed):
    twins = gl.twins(pd.DataFrame(placed).drop(columns=["latitude", "longitude", "geometry"]))
    assert len(twins) == 1 and twins.metres_apart.isna().all()


def test_a_filtered_table_skips_what_you_left_out(placed):
    some = placed[~placed.gauge.isin(["x:mid", "y:mid"])]
    assert list(gl.downstream(some, "x:top").gauge) == ["x:low", "x:mouth"]
    links = gl.links(some).set_index("gauge")
    assert links.next_site["x:top"] == "x:low" and links.km["x:top"] == pytest.approx(70, abs=0.01)


def test_one_listing_of_a_site_is_enough(placed):
    some = placed[placed.gauge != "x:mid"]
    links = gl.links(some).set_index("gauge")
    assert links.next_site["x:top"] == "x:mid" and links.next_site["y:mid"] == "x:low"


def test_a_table_reopened_with_polars_gives_the_same_answers(placed, tmp_path):
    polars = pytest.importorskip("polars")
    placed.to_csv(tmp_path / "placed.csv", index=False)
    for before, after in zip(answers(placed), answers(polars.read_csv(tmp_path / "placed.csv"))):
        pd.testing.assert_frame_equal(before, after, check_dtype=False)


def test_a_table_without_names_and_agencies_works(maps):
    bare = table().drop(columns=["station_name", "provider_id"]).drop(index=3)
    down = gl.downstream(gl.place(bare), "top")
    assert list(down.gauge) == ["mid", "low", "mouth"]
    assert set(down.name) == {""} and set(down.agency) == {""}


# What can go wrong


def test_a_station_number_alone_is_enough_to_get_a_hint(placed):
    with pytest.raises(ValueError, match="x:top"):
        gl.downstream(placed, "top")


def test_a_typing_error_gets_a_hint(placed):
    with pytest.raises(ValueError, match="x:south"):
        gl.upstream(placed, "x:soutg")


@pytest.mark.parametrize("name", ["Upper bridge", "upper", "Uper bridge"])
def test_a_name_gets_the_id_that_goes_with_it(placed, name):
    with pytest.raises(ValueError, match=r"Did you mean 'x:top' \(Upper bridge\)"):
        gl.downstream(placed, name)


def test_ids_that_are_numbers_can_be_given_as_numbers(maps):
    numbers = table([(5_114_000, None, "", 40, 0), (5_114_100, None, "", 10, 0)])
    assert list(gl.downstream(gl.place(numbers), 5_114_000).gauge) == ["5114100"]


def test_an_id_that_lost_its_zero_gets_a_hint(maps):
    with pytest.raises(ValueError, match="05114000"):
        gl.downstream(gl.place(table([("05114000", None, "", 40, 0)])), 5_114_000)


def test_a_gauge_without_a_river_says_why(placed):
    for walk in (gl.downstream, gl.upstream):
        with pytest.raises(ValueError, match="no river within"):
            walk(placed, "x:lost")


@pytest.mark.parametrize("walk", [gl.links, gl.twins, lambda t: gl.downstream(t, "x:top")])
def test_a_table_that_was_never_placed_is_explained(walk):
    with pytest.raises(ValueError, match="place"):
        walk(table())


def test_two_tables_put_together_with_a_gauge_twice_are_explained(placed):
    with pytest.raises(ValueError, match="x:top"):
        gl.links(pd.concat([placed, placed.iloc[[4]]]))


def test_an_empty_table_gives_empty_answers(maps):
    placed = gl.place(table().iloc[:0])
    assert len(gl.links(placed)) == len(gl.twins(placed)) == 0
