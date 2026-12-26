"""Finding gauges that more than one agency publishes. The river map isn't needed here."""

from __future__ import annotations

import re
import unicodedata

import numpy as np
import pandas as pd
import shapely

from .rivers import KM_PER_DEGREE

#: Listings this close are one gauge, whatever they are called.
SAME_SPOT_KM = 0.1
#: This close, their published areas have to agree within 5 %.
SAME_AREA_KM = 0.5
#: And this close, their names have to share a word.
SAME_NAME_KM = 1.0

#: Words that say nothing about the place.
COMMON = frozenset(
    "the near river pegel station bei sur les rio des aval amont pont "
    "old new creek von der den upp nedre".split()
)


def group(ids, agency, name, lat, lon, area) -> np.ndarray:
    """Give all listings of one gauge the same site: the first of their ids in the alphabet.

    A site never holds two listings of one agency.
    """
    words: dict[int, frozenset[str]] = {}
    twins = []
    for i, j, km in zip(*_neighbours(agency, lat, lon)):
        for k in (i, j):
            if k not in words:
                words[k] = _words(name[k])
        shared = len(words[i] & words[j])
        alike = shared / max(1, len(words[i] | words[j]))
        ratio = max(area[i], area[j]) / min(area[i], area[j])  # missing if one is missing
        if (
            km <= SAME_SPOT_KM
            or (km <= SAME_AREA_KM and ratio < 1.05)
            or (km <= SAME_NAME_KM and shared)
        ):
            # Half a km of distance weighs as much as a completely different name. The ids
            # decide between equals, so that the order of the rows makes no difference.
            twins.append((km - 0.5 * alike, *sorted((ids[i], ids[j])), i, j))

    leader = list(range(len(ids)))
    agencies: dict[int, set[str]] = {}

    def lead(i: int) -> int:
        while leader[i] != i:
            leader[i] = leader[leader[i]]
            i = leader[i]
        return i

    for *_, i, j in sorted(twins):
        a, b = lead(i), lead(j)
        in_a, in_b = agencies.get(a, {agency[a]}), agencies.get(b, {agency[b]})
        if a != b and not in_a & in_b:
            leader[a] = b
            agencies[b] = in_a | in_b
    first = sorted(range(len(ids)), key=lambda i: ids[i], reverse=True)
    site = {lead(i): ids[i] for i in first}  # the last one written is the first by name
    return np.array([site[lead(i)] for i in range(len(ids))], dtype=object)


def share(site: np.ndarray, area: np.ndarray) -> np.ndarray:
    """The area of each gauge, or the middle one of its site when it has none."""
    middle = pd.Series(area).groupby(site).transform("median").to_numpy(float)
    return np.where(np.isnan(area), middle, area)


def _neighbours(agency, lat, lon) -> tuple[list[int], list[int], list[float]]:
    """Pairs of gauges of different agencies, up to 1 km apart."""
    use = np.flatnonzero((agency != "") & ~np.isnan(lat))
    lat, lon = lat[use], lon[use]
    narrow = np.maximum(np.cos(np.radians(lat)), 0.01)
    high = SAME_NAME_KM / KM_PER_DEGREE
    wide = high / narrow
    boxes = shapely.box(lon - wide, lat - high, lon + wide, lat + high)
    i, j = shapely.STRtree(shapely.points(lon, lat)).query(boxes)
    i, j = i[i < j], j[i < j]
    km = KM_PER_DEGREE * np.hypot((lon[i] - lon[j]) * narrow[i], lat[i] - lat[j])
    keep = (km <= SAME_NAME_KM) & (agency[use[i]] != agency[use[j]])
    return use[i[keep]].tolist(), use[j[keep]].tolist(), km[keep].tolist()


def _words(name: str) -> frozenset[str]:
    letters = unicodedata.normalize("NFKD", name.lower())
    letters = "".join(c for c in letters if not unicodedata.combining(c))
    return frozenset(w for w in re.findall(r"[^\W_]+", letters) if len(w) > 2) - COMMON
