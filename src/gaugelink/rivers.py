"""Numbering the pieces of a river map, and choosing the right piece for a gauge.

The rules and their limits were tested on 48,301 gauges, see ``benchmarks/``.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
import shapely

KM_PER_DEGREE = 111.195

#: Rivers further from the gauge than this are not looked at.
REACH_KM = 5.0
#: Without an area to compare, the river must be this close.
REACH_WITHOUT_AREA_KM = 1.0

#: How far a published area may lie outside what the piece drains.
FITS = np.log(1.2)
FITS_ROUGHLY = np.log(1.5)
#: Below a split, an agency may count only part of the land above it, but not less than this
#: part of all the land. A gauge that drains less may be on a brook that the map leaves out.
SMALLEST_PART = 0.05

#: What a km of distance costs, against an area that is off by a factor (natural log).
COST_PER_KM = 0.15
#: How much closer a river may seem when it is larger, per natural log of its area.
BONUS_FOR_SIZE = 0.12

#: The map starts a river where about this much land drains to it.
FIRST_KM2 = 10.0

#: Closer than this to the river's end on the map, the gauge may measure the sea.
END_KM = 2.0


@dataclass
class Network:
    """One entry per piece. B is downstream of A when ``B.first <= A.first < B.last``."""

    first: np.ndarray
    last: np.ndarray
    km_below: np.ndarray  # length of all pieces further down


def number(rivers) -> Network:
    """Number the pieces from the river ends up, so that all pieces upstream of one
    piece have the numbers that follow its own."""
    ids = rivers.HYRIV_ID.to_numpy()
    length = rivers.LENGTH_KM.to_numpy(float)
    below = pd.Index(ids).get_indexer(rivers.NEXT_DOWN)  # -1 where a river ends
    count, end = len(ids), below < 0

    # Walk down all rivers at once, doubling the stride each time.
    stride = np.where(end, np.arange(count), below)
    steps = np.where(end, 0, 1)
    km_below = np.where(end, 0.0, length[stride])
    while (stride[stride] != stride).any():
        steps = steps + steps[stride]
        km_below = km_below + km_below[stride]
        stride = stride[stride]

    # Each piece comes after the one it flows into, and larger branches come first.
    order = np.lexsort((-rivers.UPLAND_SKM.to_numpy(float), steps)).tolist()
    below = below.tolist()
    size = [1] * count  # the piece itself and everything upstream
    for i in reversed(order):
        if below[i] >= 0:
            size[below[i]] += size[i]
    # HydroRIVERS ids are in blocks of ten million per region. Using the same blocks
    # keeps the numbers of different regions apart.
    free_at_top = int(ids.min()) // 10_000_000 * 10_000_000
    first, free = [0] * count, [0] * count
    for i in order:
        if below[i] < 0:
            first[i] = free_at_top
            free_at_top += size[i]
        else:
            first[i] = free[below[i]]
            free[below[i]] += size[i]
        free[i] = first[i] + 1
    first = np.array(first)
    return Network(first, first + np.array(size), km_below)


def near(rivers, lat: np.ndarray, lon: np.ndarray) -> pd.DataFrame:
    """All pieces within reach of each gauge.

    ``row`` of the gauge, row of the ``piece``, ``km`` between them, how far ``along`` the
    piece (0 is its upper end, 1 its lower), and ``lat``, ``lon`` of that point on the river.
    """
    lines = rivers.geometry.to_numpy()
    narrow = np.maximum(np.cos(np.radians(lat)), 0.01)  # degrees of longitude shrink northwards
    high = REACH_KM / KM_PER_DEGREE
    wide = high / narrow
    boxes = shapely.box(lon - wide, lat - high, lon + wide, lat + high)
    row, piece = shapely.STRtree(lines).query(boxes)

    # Redraw each piece in km, with its gauge at (0, 0).
    xy, line = shapely.get_coordinates(lines[piece], return_index=True)
    x_scale = KM_PER_DEGREE * narrow[row]
    x = (xy[:, 0] - lon[row][line]) * x_scale[line]
    y = (xy[:, 1] - lat[row][line]) * KM_PER_DEGREE
    drawn = shapely.linestrings(np.column_stack([x, y]), indices=line)
    gauge = shapely.points(0, 0)
    along = shapely.line_locate_point(drawn, gauge, normalized=True)
    point = shapely.line_interpolate_point(drawn, along, normalized=True)
    found = pd.DataFrame(
        {
            "row": row,
            "piece": piece,
            "km": shapely.distance(drawn, gauge),
            "along": along,
            "lat": lat[row] + shapely.get_y(point) / KM_PER_DEGREE,
            "lon": lon[row] + shapely.get_x(point) / x_scale,
        }
    )
    return found[found.km <= REACH_KM].reset_index(drop=True)


def choose(found, rivers, km_below, area, borrowed) -> pd.DataFrame:
    """Choose one of the pieces found near each gauge, and say how sure that is.

    ``area`` is the published drainage area of each gauge, or missing. ``borrowed``
    tells whether it was published for the gauge's twin.

    One row per gauge: ``piece`` (-1 for none), ``km``, ``lat``, ``lon``, ``km_to_end`` of
    the river, ``drains`` (km2 at that spot, on the map), ``sure`` and ``why``.
    """
    upland = rivers.UPLAND_SKM.to_numpy(float)
    catch = rivers.CATCH_SKM.to_numpy(float)
    length = rivers.LENGTH_KM.to_numpy(float)

    all_near = found.assign(upland=upland[found.piece], area=area[found.row])
    least = np.maximum(all_near.upland - catch[found.piece], 0.5)
    off = np.maximum(np.log(least / all_near.area), np.log(all_near.area / all_near.upland))
    own = rivers.get("OWN_SKM", rivers.UPLAND_SKM).to_numpy(float)[found.piece]
    smallest = np.maximum(own / np.exp(FITS), SMALLEST_PART * all_near.upland)
    all_near["part"] = (
        (own < all_near.upland)
        & all_near.area.between(smallest, least)
        & (off > FITS_ROUGHLY)
        & (all_near.km <= REACH_WITHOUT_AREA_KM)
    )
    all_near["off"] = off.clip(lower=0).mask(all_near.part, FITS_ROUGHLY)
    known = all_near.area.notna()
    all_near["score"] = np.where(
        known,
        all_near.off + COST_PER_KM * all_near.km,
        all_near.km - BONUS_FOR_SIZE * np.log(all_near.upland.clip(lower=1)),
    )
    possible = all_near[known | (all_near.km <= REACH_WITHOUT_AREA_KM)]
    best = possible.sort_values(["row", "score"]).drop_duplicates("row").set_index("row")

    larger = all_near[~known].join(best.upland.rename("chosen"), on="row")
    larger = larger[larger.upland > 2 * larger.chosen]
    larger = larger.sort_values(["row", "km"]).drop_duplicates("row").set_index("row")

    out = best.reindex(range(len(area)))
    out["larger_km"] = larger.km.reindex(out.index).fillna(np.inf)
    out["larger_by"] = (larger.upland / larger.chosen).reindex(out.index)
    out["area"] = area
    out["borrowed"] = borrowed
    out["near_any"] = np.isin(np.arange(len(area)), found.row)
    piece = out.piece.fillna(-1).astype(int)
    out["km_to_end"] = km_below[piece] + (1 - out.along) * length[piece]
    starts_here = ~rivers.HYRIV_ID.isin(rivers.NEXT_DOWN).to_numpy()
    at_upper_end = np.where(starts_here, np.minimum(FIRST_KM2, upland), upland - catch)[piece]
    out["drains"] = at_upper_end + out.along * (upland[piece] - at_upper_end)

    answers = [_judge(gauge) for gauge in out.itertuples()]
    out["sure"] = pd.Series([a[0] for a in answers], index=out.index, dtype=object)
    out["why"] = pd.Series([a[1] for a in answers], index=out.index, dtype=object)
    out["piece"] = piece.where(out.sure != "none", -1)
    return out[["piece", "km", "lat", "lon", "km_to_end", "drains", "sure", "why"]]


def _judge(gauge) -> tuple[str, str]:
    """How sure the chosen piece is, and why."""
    if not gauge.near_any:
        return "none", f"no river within {REACH_KM:.0f} km"
    if gauge.area == gauge.area:  # it isn't missing
        return _judge_by_area(gauge)
    return _judge_by_position(gauge)


def _judge_by_area(gauge) -> tuple[str, str]:
    if gauge.off > FITS_ROUGHLY:
        whose = "its twin's" if gauge.borrowed else "the published"
        return "none", f"no river here drains {whose} {_size(gauge.area)}"
    whose = "its twin's area" if gauge.borrowed else "published area"
    if gauge.part:
        why = f"{whose} counts only part of the land above a split, {_distance(gauge.km)} from the river"
    elif gauge.off <= FITS:
        why = f"{whose} fits, {_distance(gauge.km)} from the river"
    else:
        percent = 100 * np.expm1(gauge.off)
        why = f"{whose} is {percent:.0f}% off, {_distance(gauge.km)} from the river"
    if gauge.area < 50:
        why += "; the map is rough for streams this small"
    if gauge.off <= FITS and gauge.km <= 1 and gauge.area >= 50:
        return "high", why
    if gauge.km <= 2 and gauge.area >= 10:
        return "middle", why
    return "low", why


def _judge_by_position(gauge) -> tuple[str, str]:
    if gauge.piece != gauge.piece:  # missing: nothing close enough
        return "none", f"no published area, and no river within {REACH_WITHOUT_AREA_KM:.0f} km"
    why = f"no published area; {_distance(gauge.km)} from the river"
    if gauge.km_to_end < END_KM:
        return "low", (
            f"{why}, at its end on the map, so the gauge may measure the sea or a larger river"
        )
    if gauge.larger_km <= REACH_KM:
        why += f"; a river {gauge.larger_by:.0f} times larger is {_distance(gauge.larger_km)} away"
    if gauge.drains < 100:
        why += f"; it drains only {_size(gauge.drains)} on the map"
    if gauge.km <= 0.25 and gauge.larger_km > REACH_KM and gauge.drains >= 100:
        return "high", why
    if gauge.km <= 0.5 and gauge.larger_km > 1 and gauge.drains >= 10:
        return "middle", why
    return "low", why


def _distance(km: float) -> str:
    return f"{1000 * km:.0f} m" if km < 0.9995 else f"{km:.1f} km"


def _size(area: float) -> str:
    return f"{area:,.0f} km²" if area >= 10 else f"{area:.2g} km²"
