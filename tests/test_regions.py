import numpy as np
from conftest import at

from gaugelink import regions


def split(*places):
    lat, lon = map(np.array, zip(*places))
    return {region: list(rows) for region, rows in regions.split(lat, lon).items()}


def test_each_gauge_goes_to_the_region_it_lies_in(maps):
    lat, lon = at(40, 1)
    assert split(at(40, 1), (lat, lon + 40), at(10, 1)) == {"europe": [0, 2], "asia": [1]}


def test_a_gauge_just_off_the_coast_goes_to_that_region(maps):
    assert split(at(-16, 0)) == {"europe": [0]}


def test_between_two_regions_the_nearer_one_wins(maps):
    # The gap is 8 km wide: 2 km from one side, 6 km from the other.
    assert split(at(102, 0), at(106, 0)) == {"europe": [0], "siberia": [1]}


def test_a_gauge_far_out_at_sea_has_no_region(maps):
    assert split(at(-300, 0), at(40, 1)) == {"europe": [1]}


def test_a_gauge_without_a_position_has_no_region(maps):
    assert split((np.nan, np.nan), at(40, 1)) == {"europe": [1]}
