"""Numbering the pieces of a river map, and choosing the right piece for a gauge.

The rules and their limits were tested on 48,775 gauges, see ``benchmarks/``.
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

#: Two gauges with the same river name agree when one is downstream of the other, and
#: neither drains more than this many times as much. A brook isn't the same river.
SAME_RIVER = 5
#: This many must agree, and at least half of those that were asked.
ENOUGH = 2
#: Then the river may be this far from the gauge.
REACH_WITH_NAME_KM = 2.5
#: How much worse it may fit the position than another river, for each gauge that agrees.
KM_PER_VOTE = 0.3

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


def choose(found, rivers, network, area, borrowed, namesakes=None) -> pd.DataFrame:
    """Choose one of the pieces found near each gauge, and say how sure that is.

    ``area`` is the published drainage area of each gauge, or missing. ``borrowed``
    tells whether it was published for the gauge's twin. ``namesakes`` are pairs of rows, a
    gauge and one with the same river name. They help where there is no area.

    One row per gauge: ``piece`` (-1 for none), ``km``, ``lat``, ``lon``, ``km_to_end`` of
    the river, ``drains`` (km2 at that spot, on the map), ``sure`` and ``why``.
    """
    upland = rivers.UPLAND_SKM.to_numpy(float)
    catch = rivers.CATCH_SKM.to_numpy(float)
    length = rivers.LENGTH_KM.to_numpy(float)
    starts_here = ~rivers.HYRIV_ID.isin(rivers.NEXT_DOWN).to_numpy()
    at_upper_end = np.where(starts_here, np.minimum(FIRST_KM2, upland), upland - catch)

    all_near = found.assign(upland=upland[found.piece], area=area[found.row])
    at_upper_end = at_upper_end[found.piece]
    all_near["drains"] = at_upper_end + found.along * (all_near.upland - at_upper_end)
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
    best = possible.sort_values(["row", "score"]).drop_duplicates("row")
    best = _ask_namesakes(all_near, best, network, namesakes)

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
    out["km_to_end"] = network.km_below[piece] + (1 - out.along) * length[piece]

    answers = [_judge(gauge) for gauge in out.itertuples()]
    out["sure"] = pd.Series([a[0] for a in answers], index=out.index, dtype=object)
    out["why"] = pd.Series([a[1] for a in answers], index=out.index, dtype=object)
    out["piece"] = piece.where(out.sure != "none", -1)
    return out[["piece", "km", "lat", "lon", "km_to_end", "drains", "sure", "why"]]


def _ask_namesakes(all_near, best, network, namesakes) -> pd.DataFrame:
    """The best piece for each gauge, once the gauges with the same river name had their say.

    ``asked`` is how many there were, ``agree`` how many of them are on this river, and
    ``by_name`` tells whether they changed the choice.
    """
    all_near = all_near.assign(asked=0, agree=0, by_name=False)
    if namesakes is not None:
        gauge, other = namesakes
        on_a_river = best[best.area.isna() | (best.off <= FITS_ROUGHLY)].set_index("row")
        theirs = on_a_river[["piece", "drains"]].reindex(other).set_axis(gauge).dropna()
        theirs = theirs.add_suffix("_2")
        mine = all_near[all_near.area.isna() & (all_near.km <= REACH_WITH_NAME_KM)]
        pairs = mine[["row", "piece", "drains"]].join(theirs, on="row", how="inner")
        a, b = pairs.piece.to_numpy(int), pairs.piece_2.to_numpy(int)
        a_below_b = (network.first[a] <= network.first[b]) & (network.first[b] < network.last[a])
        b_below_a = (network.first[b] <= network.first[a]) & (network.first[a] < network.last[b])
        agree = (
            (a_below_b | b_below_a)
            & (pairs.drains <= SAME_RIVER * pairs.drains_2)
            & (pairs.drains_2 <= SAME_RIVER * pairs.drains)
        )
        votes = agree.groupby(level=0).agg(["size", "sum"])
        all_near.loc[votes.index, ["asked", "agree"]] = votes.to_numpy()

    best = all_near.loc[best.index].set_index("row")
    named = all_near[_enough(all_near.agree, all_near.asked)].assign(by_name=True)
    named = named.sort_values(["row", "score"]).drop_duplicates("row").set_index("row")
    now = best[["score", "agree"]].reindex(named.index)
    fits_worse = named.score - now.score
    change = now.score.isna() | ((now.agree == 0) & (fits_worse <= KM_PER_VOTE * named.agree))
    return pd.concat([best.drop(named.index[change], errors="ignore"), named[change]])


def _enough(agree, asked):
    return (agree >= ENOUGH) & (2 * agree >= asked)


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
    at_the_end = gauge.km_to_end < END_KM
    if at_the_end:
        why += ", at its end on the map, so the gauge may measure the sea or a larger river"
    elif gauge.larger_km <= REACH_KM:
        why += f"; a river {gauge.larger_by:.0f} times larger is {_distance(gauge.larger_km)} away"
    if gauge.drains < 100 and not at_the_end:
        why += f"; it drains only {_size(gauge.drains)} on the map"

    # The map leaves out most small streams, so a small one is often the wrong one.
    most = 0 if at_the_end or gauge.drains < 10 else 1 if gauge.drains < 100 else 2
    if gauge.km <= 0.25 and gauge.larger_km > REACH_KM:
        level = 2
    elif gauge.km <= 0.5 and gauge.larger_km > 1:
        level = 1
    else:
        level = 0
    level = min(level, most)
    namesakes = f"{gauge.asked:.0f} gauges nearby with this river name"
    if gauge.by_name:
        level = 1 if gauge.drains >= 100 else 0
        why += f"; the name decided: {gauge.agree:.0f} of {namesakes} are on it"
    elif _enough(gauge.agree, gauge.asked):
        level += 1
        why += f"; {gauge.agree:.0f} of {namesakes} agree"
    elif gauge.agree == 0 and gauge.asked >= ENOUGH:
        level -= 1
        why += f"; none of {namesakes} agrees"
    return ("low", "middle", "high")[min(max(level, 0), most)], why


def _distance(km: float) -> str:
    return f"{1000 * km:.0f} m" if km < 0.9995 else f"{km:.1f} km"


def _size(area: float) -> str:
    return f"{area:,.0f} km²" if area >= 10 else f"{area:.2g} km²"
