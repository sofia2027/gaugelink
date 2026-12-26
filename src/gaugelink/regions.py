"""Which river map each gauge belongs to."""

from __future__ import annotations

import numpy as np
import pyhydrosheds as hs
import shapely

from .rivers import KM_PER_DEGREE

#: Gauges on the coast can lie a little outside the outlines of the land.
REACH_KM = 10.0


def split(lat: np.ndarray, lon: np.ndarray) -> dict[str, np.ndarray]:
    """The rows of the gauges in each region. Regions without gauges are left out, and
    so are gauges without a position or far from all land on the maps."""
    region_of = np.full(len(lat), "", dtype=object)
    nearest = np.full(len(lat), np.inf)
    outside = np.flatnonzero(~np.isnan(lat))
    # In degrees. Generous in the far north, which does no harm: no river is that far away.
    reach = REACH_KM / KM_PER_DEGREE / np.maximum(np.cos(np.radians(lat)), 0.01)
    for region in hs.REGIONS:
        for land in hs.basins(region, 1, progress=False).geometry:
            shapely.prepare(land)
            inside = shapely.contains_xy(land, lon[outside], lat[outside])
            region_of[outside[inside]] = region
            outside = outside[~inside]

            points = shapely.points(lon[outside], lat[outside])
            close = shapely.dwithin(land, points, reach[outside])
            rows, distance = outside[close], shapely.distance(land, points[close])
            closer = distance < nearest[rows]
            region_of[rows[closer]] = region
            nearest[rows[closer]] = distance[closer]
    rows = {region: np.flatnonzero(region_of == region) for region in hs.REGIONS}
    return {region: r for region, r in rows.items() if len(r)}
