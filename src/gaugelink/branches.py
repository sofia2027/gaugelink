"""Places where a river splits, which the river map can't show.

In HydroRIVERS every piece of river flows into exactly one other piece. Where a river splits, the
map follows one branch, and the other one starts further down as a small stream of its own.
``splits.csv`` lists the splits that were checked by hand. This module puts them on the map.
"""

from __future__ import annotations

from functools import cache
from importlib.resources import files

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

from . import rivers

#: What is written down for each split. The branch leaves the river at ``lat``, ``lon`` on the
#: piece ``river_id``, and starts on the map with the piece ``branch_id``. In between it is
#: missing. ``via`` has more points of that bit, as "lat lon; lat lon". The piece ``last_id`` is
#: the last one with the name of the branch: below it, its water is in another river.
BY_HAND = ["region", "river", "branch", "lat", "lon", "via", "river_id", "branch_id", "last_id", "source"]

#: What walking needs, so that it works without the map. ``tools/splits.py`` fills this in.
#: Both ``km`` are distances from the split to the end of the river on the map, first along the
#: river itself, then along the branch.
NUMBERS = ["leaves_first", "leaves_last", "leaves_km", "starts_first", "starts_km", "ends_first"]

_FROM_MAP = ["HYRIV_ID", "NEXT_DOWN", "LENGTH_KM", "CATCH_SKM", "UPLAND_SKM", "geometry"]


def splits() -> pd.DataFrame:
    """The places where gaugelink knows that a river splits.

    One row per split: the ``branch`` that leaves the ``river`` at ``lat``, ``lon``, and the
    ``source`` where this can be checked. The other three are pieces of HydroRIVERS: the branch
    leaves ``river_id``, starts with ``branch_id``, and keeps its name down to ``last_id``.
    """
    return known().drop(columns=["via", *NUMBERS])


@cache
def known() -> pd.DataFrame:
    """The whole list. Everyone gets the same table, so don't change it."""
    with files(__package__).joinpath("splits.csv").open(encoding="utf-8") as file:
        return pd.read_csv(file, dtype={"via": str}).fillna({"via": ""})


def locate(splits, river_map, network) -> pd.DataFrame:
    """Find some splits on the river map of their region, one row per split.

    ``leaves`` and ``starts`` are the rows of the two pieces in the map, ``along`` is where on
    the first one the branch leaves (0 is its upper end, 1 its lower). ``line`` is the bit that
    the map is missing, ``km`` its length. NUMBERS come with it.
    """
    row = pd.Index(river_map.HYRIV_ID).get_indexer
    leaves, starts, ends = row(splits.river_id), row(splits.branch_id), row(splits.last_id)
    lat, lon = splits.lat.to_numpy(float), splits.lon.to_numpy(float)
    on_river = rivers.near(river_map.iloc[leaves], lat, lon)
    on_river = on_river[on_river.row == on_river.piece].set_index("row").reindex(range(len(splits)))

    lines, km = [], []
    for split, spot, start in zip(splits.itertuples(), on_river.itertuples(), starts):
        via = [[float(v) for v in point.split()][::-1] for point in split.via.split(";") if point]
        first_on_map = river_map.geometry.iloc[start].coords[0]
        line = np.array([(spot.lon, spot.lat), *via, first_on_map])
        steps = np.diff(line, axis=0) * [np.cos(np.radians(split.lat)), 1]
        lines.append(shapely.LineString(line))
        km.append(rivers.KM_PER_DEGREE * np.hypot(*steps.T).sum())

    length = river_map.LENGTH_KM.to_numpy(float)
    along = on_river.along.to_numpy()
    return pd.DataFrame(
        {
            "leaves": leaves,
            "starts": starts,
            "along": along,
            "line": lines,
            "km": km,
            "leaves_first": network.first[leaves],
            "leaves_last": network.last[leaves],
            "leaves_km": (network.km_below[leaves] + (1 - along) * length[leaves]).round(3),
            "starts_first": network.first[starts],
            "starts_km": (network.km_below[starts] + length[starts] + km).round(3),
            "ends_first": network.first[ends],
        },
        index=splits.index,
    )


def add(river_map, network, splits) -> tuple[gpd.GeoDataFrame, rivers.Network]:
    """The river map with the missing bits of the branches as extra pieces, and with the land
    above each split counted for its branch too.

    ``splits`` has the splits of this region. The extra pieces have the ``HYRIV_ID`` of the
    piece they flow into. Their numbers are that piece's ``first`` twice, a range with nothing
    in it: no side stream flows into them. ``OWN_SKM`` is the land without any branches, as the
    map has it.
    """
    if not len(splits):
        return river_map, network
    found = locate(splits, river_map, network)
    if not np.allclose(found[NUMBERS], splits[NUMBERS], rtol=0, atol=0.01):
        raise RuntimeError(
            f"The river map of {splits.region.iloc[0]} isn't the one that gaugelink's list of "
            "splits was made for. Please update gaugelink: pip install --upgrade gaugelink"
        )
    drains = _drains(found, river_map, network)
    first, starts = network.first, found.starts.to_numpy()
    ids = river_map.HYRIV_ID.to_numpy()[starts]
    bits = gpd.GeoDataFrame(
        {
            "HYRIV_ID": ids,
            "NEXT_DOWN": ids,
            "LENGTH_KM": found.km.to_numpy(),
            "CATCH_SKM": 0.0,
            "UPLAND_SKM": _above_split(found, drains, river_map),
            "OWN_SKM": 0.0,
        },
        geometry=found.line.to_numpy(),
        crs=river_map.crs,
    )
    river_map = river_map[_FROM_MAP].assign(UPLAND_SKM=drains, OWN_SKM=river_map.UPLAND_SKM)
    longer = pd.concat([river_map, bits], ignore_index=True)
    upper_end = network.km_below[starts] + river_map.LENGTH_KM.to_numpy(float)[starts]
    return longer, rivers.Network(
        first=np.append(first, first[starts]),
        last=np.append(network.last, first[starts]),
        km_below=np.append(network.km_below, upper_end),
    )


def _above_split(found, drains, river_map) -> np.ndarray:
    """The land above each split, when ``drains`` is the land above each piece's lower end."""
    leaves = found.leaves.to_numpy()
    catch = river_map.CATCH_SKM.to_numpy(float)[leaves]
    return drains[leaves] - (1 - found.along.to_numpy()) * catch


def _drains(found, river_map, network) -> np.ndarray:
    """The land that drains to each piece, over branches too.

    Land that gets to a piece in several ways counts once. When a river sends water to a branch
    in two places, the land above the lower one has all the land above the upper one in it.
    """
    drains = river_map.UPLAND_SKM.to_numpy(float).copy()
    first, last = network.first, network.last
    leaves, starts, along = (found[name].to_numpy() for name in ("leaves", "starts", "along"))

    def above(pieces, others):
        """Whether each of ``others`` is upstream of each of ``pieces``, or the same."""
        return (first[pieces][:, None] <= first[others]) & (first[others] < last[pieces][:, None])

    fed = np.zeros(len(drains), dtype=bool)
    for start in starts:
        fed |= (first <= first[start]) & (first[start] < last)
    fed = np.flatnonzero(fed)

    # Tables of True and False with a column per split: does its water get to this split, or to
    # this piece? First over its own branch only, then over others too.
    to_split, to_piece = above(leaves, starts), above(fed, starts)
    while (more := to_split | to_split @ to_split).sum() > to_split.sum():
        to_split = more
    to_piece |= to_piece @ to_split

    # Leave out the splits with land that also gets there from a split below them, or on the map.
    order = np.lexsort([along, first[leaves]]).argsort()
    same = leaves[:, None] == leaves
    has_all_of = np.where(same, order[:, None] > order, above(leaves, leaves))
    counts = to_piece & ~(to_piece @ has_all_of) & ~above(fed, leaves)
    drains[fed] += counts @ _above_split(found, drains, river_map)
    return drains
