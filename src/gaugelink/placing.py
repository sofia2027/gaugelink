"""place(): the one function that needs the river maps."""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
import pyhydrosheds as hs
import shapely

from . import branches, names, regions, rivers, sites, tables


def place(gauges, region: str | None = None) -> gpd.GeoDataFrame:
    """Put each gauge on its river.

    Parameters
    ----------
    gauges
        A table with one row per gauge (pandas, GeoPandas or Polars), or the path of a CSV
        file. It needs the columns ``station_id``, ``latitude`` and ``longitude``. An
        ``agency``, a ``station_name``, the ``river`` and the published ``drainage_area_km2``
        help to choose the right river. RivRetrieve's list of gauges works as it is.
    region
        A name from ``pyhydrosheds.REGIONS``, if you know that all gauges are in it. Without
        it, the region of each gauge is looked up.

    Returns
    -------
    geopandas.GeoDataFrame
        Your table with these columns added:

        ``gauge``
            The gauge's id, written as ``agency:station``.
        ``river_id``
            The piece of river it sits on (``HYRIV_ID`` in HydroRIVERS).
        ``river_lat``, ``river_lon``
            The point on the river.
        ``km_to_river``, ``km_to_mouth``
            Distance to the river, and along the river to its end on the map.
        ``drains_km2``, ``drains_from``
            Land that drains to the gauge, and where that number comes from: the
            ``agency``, its ``twin`` or the ``river map``.
        ``sure``, ``why``
            ``high``, ``middle``, ``low`` or ``none``, and the reason in plain words.
        ``site``
            The same for all listings of one gauge.
        ``branch_first``, ``branch_last``
            Two numbers that ``upstream``, ``downstream`` and ``links`` need.

    The first time, this downloads the river map of the region (9 to 108 MB).
    """
    if region is not None:
        region = _region_name(region)
    known = tables.read(gauges)
    site = sites.group(known.ids, known.agency, known.name, known.lat, known.lon, known.area)
    area = sites.share(site, known.area)
    borrowed = np.isnan(known.area) & ~np.isnan(area)

    if region is None:
        rows_in = regions.split(known.lat, known.lon)
    else:
        rows_in = {region: np.flatnonzero(known.problem == "")}

    on_river = pd.DataFrame(np.nan, index=range(len(known.ids)), columns=_ON_RIVER)
    sure = np.full(len(known.ids), "none", dtype=object)
    why = np.where(known.problem != "", known.problem, "not on any of the river maps")
    for name, rows in rows_in.items():
        if len(rows):
            # The map isn't kept in a variable, so only one is in memory at a time.
            on_river.iloc[rows], sure[rows], why[rows] = _on_river(
                *_with_branches(hs.rivers(name), name),
                known.lat[rows],
                known.lon[rows],
                area[rows],
                borrowed[rows],
                known.river[rows],
                known.ids[rows],
            )

    drains_from = np.where(np.isnan(on_river.drains_km2), None, "river map")
    drains_from[~np.isnan(area)] = "agency"
    drains_from[borrowed] = "twin"
    new = {
        "gauge": known.ids,
        **{column: on_river[column].to_numpy() for column in _ON_RIVER},
        "drains_km2": np.where(np.isnan(area), on_river.drains_km2, area),
        "drains_from": drains_from,
        "sure": sure,
        "why": [_with_note(w, n) for w, n in zip(why, known.note)],
        "site": site,
    }
    for column in ("river_id", "branch_first", "branch_last"):
        new[column] = pd.array(new[column], dtype="Int64")
    return _put_together(known, new)


#: What the river map says about a gauge.
_ON_RIVER = [
    "river_id",
    "river_lat",
    "river_lon",
    "km_to_river",
    "km_to_mouth",
    "drains_km2",
    "branch_first",
    "branch_last",
]


def _with_branches(river_map, region: str) -> tuple[gpd.GeoDataFrame, rivers.Network]:
    """The river map and its numbers, with the branches where a river splits."""
    splits = branches.known()
    return branches.add(river_map, rivers.number(river_map), splits[splits.region == region])


def _on_river(river_map, network, lat, lon, area, borrowed, river, ids) -> tuple[np.ndarray, ...]:
    """The columns of _ON_RIVER, ``sure`` and ``why`` for the gauges of one region."""
    found = rivers.near(river_map, lat, lon)
    namesakes = names.namesakes(river, ids, lat, lon)
    chosen = rivers.choose(found, river_map, network, area, borrowed, namesakes)
    piece = chosen.piece.to_numpy()
    numbers = np.column_stack(
        [
            river_map.HYRIV_ID.to_numpy()[piece],
            chosen.lat.round(6),
            chosen.lon.round(6),
            chosen.km.round(3),
            chosen.km_to_end.round(3),
            chosen.drains.round(1),
            network.first[piece],
            network.last[piece],
        ]
    )
    numbers[piece < 0] = np.nan
    return numbers, chosen.sure.to_numpy(), chosen.why.to_numpy()


def _with_note(why: str, note: str) -> str:
    """Add that a published area was ignored, without also calling it unpublished."""
    if not note:
        return why
    if why.startswith("no published area"):
        return note + why.removeprefix("no published area")
    return f"{why}; {note}"


def _put_together(known: tables.Gauges, new: dict) -> gpd.GeoDataFrame:
    """The user's columns, then the new ones, then the points."""
    frame = known.frame
    for column in tables.NEW:
        if column not in frame:  # a "gauge" column of their own stays
            frame[column] = new[column]
    if not isinstance(frame, gpd.GeoDataFrame):
        points = shapely.points(known.lon, known.lat)
        points[np.isnan(known.lat)] = None
        frame = gpd.GeoDataFrame(frame, geometry=points, crs="EPSG:4326")
    if "geometry" in frame:
        frame = frame[[*frame.columns.drop("geometry"), "geometry"]]
    return frame


def _region_name(region) -> str:
    name = "_".join(str(region).lower().replace("-", " ").replace("_", " ").split())
    if name not in hs.REGIONS:
        raise ValueError(f"Unknown region {region!r}. Choose one of: {', '.join(hs.REGIONS)}.")
    return name
