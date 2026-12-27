"""Walking up and down the rivers, using nothing but a table that place() made.

All listings of one gauge share one place on the river, that of the surest listing.
Otherwise a gauge that lies between two listings of another one would be both upstream
and downstream of it.

Where a river splits, the walk goes on along both branches. gaugelink's own list says where.
"""

from __future__ import annotations

from dataclasses import dataclass
from difflib import get_close_matches
from heapq import heappop, heappush
from itertools import combinations

import geopandas as gpd
import numpy as np
import pandas as pd

from . import branches, tables
from .rivers import KM_PER_DEGREE

_NEEDED = ("gauge", "site", "km_to_mouth", "drains_km2", "sure", "why", "branch_first", "branch_last")
_SUREST = {"high": 0, "middle": 1, "low": 2}


def downstream(placed, gauge) -> pd.DataFrame:
    """The gauges down the river from one gauge, nearest first.

    ``placed`` is a table that came out of :func:`place`, or part of one. ``gauge`` is an id
    from its column ``gauge``. ``km`` is the distance along the river. Other listings of the
    same gauge are left out.

    Where the river splits, the gauges on every branch are listed, see :func:`splits`.
    ``branch`` names the branch that a gauge is on. It is empty on the line that the river
    map follows.
    """
    gauges = _gauges(placed)
    sites = _sites(gauges)
    here = _find(gauges, sites, gauge)
    km = _distances(sites, here, down=True)
    return _list(gauges, sites, km, np.flatnonzero(np.isfinite(km))[::-1])


def upstream(placed, gauge) -> pd.DataFrame:
    """The gauges up the river from one gauge and on all its side rivers, nearest first.

    Works like :func:`downstream`. ``direct`` tells whether the water can come from there
    without passing another gauge.
    """
    gauges = _gauges(placed)
    sites = _sites(gauges)
    here = _find(gauges, sites, gauge)
    km = _distances(sites, here, down=False)
    found = _list(gauges, sites, km, np.flatnonzero(np.isfinite(km)))
    doors = [here, *(split for split in sites.leaves if here in _next_sites(sites, split))]
    direct = sites.site[np.isin(sites.next, doors)]
    return found.assign(direct=found.site.isin(direct))


def links(placed) -> pd.DataFrame:
    """The next gauge downstream, for every gauge that is on a river.

    ``next_site`` is empty for the last gauge on a river. ``km`` is the distance along the
    river between the two. Where the river splits in between, there is one row for the next
    gauge on each branch, and ``branch`` names the branch that this next gauge is on.
    """
    gauges = _gauges(placed)
    sites = _sites(gauges)
    on_river = gauges[gauges.branch_first.notna()]
    row_of = {site: row for row, site in enumerate(sites.site)}
    steps = []
    for gauge, here in enumerate(on_river.site.map(row_of)):
        found = [(gauge, below, km) for below, km in _next_sites(sites, here).items()]
        steps += found or [(gauge, -1, np.nan)]
    steps = pd.DataFrame(steps, columns=["gauge", "below", "km"])
    gauge, below = steps.gauge.to_numpy(int), steps.below.to_numpy(int)
    last = below < 0
    return pd.DataFrame(
        {
            "gauge": on_river.gauge.to_numpy()[gauge],
            "site": on_river.site.to_numpy()[gauge],
            "next_site": np.where(last, None, sites.site[below]),
            "km": steps.km.astype(float).round(2),
            "branch": np.where(last, "", sites.branch[below]),
        }
    )


def twins(placed) -> pd.DataFrame:
    """Gauges that more than one agency publishes, one row per pair of listings."""
    frame = tables.to_pandas(placed)
    gauges = _gauges(frame)
    has_position = tables.find(frame, "lat") and tables.find(frame, "lon")
    if has_position or isinstance(frame, gpd.GeoDataFrame):
        lat, lon, _ = tables.positions(frame)
    else:
        lat = lon = np.full(len(frame), np.nan)

    several = gauges[gauges.duplicated("site", keep=False)].sort_values("gauge")
    pairs = [p for _, rows in several.groupby("site") for p in combinations(rows.index, 2)]
    a, b = np.array(pairs, dtype=int).reshape(-1, 2).T
    east = (lon[a] - lon[b]) * np.cos(np.radians(lat[a]))
    metres = 1000 * KM_PER_DEGREE * np.hypot(east, lat[a] - lat[b])
    one, other = gauges.iloc[a].reset_index(drop=True), gauges.iloc[b].reset_index(drop=True)
    return pd.DataFrame(
        {
            "site": one.site,
            "gauge_a": one.gauge,
            "gauge_b": other.gauge,
            "name_a": one["name"],
            "name_b": other["name"],
            "agency_a": one.agency,
            "agency_b": other.agency,
            "metres_apart": pd.array(metres.round(), dtype="Int64"),
        }
    )


def _gauges(placed) -> pd.DataFrame:
    """What the functions here need from a placed table, one row per gauge."""
    frame = tables.to_pandas(placed)
    missing = [column for column in _NEEDED if column not in frame]
    if missing:
        raise ValueError(
            f"This table has no column {missing[0]!r}, so its gauges aren't on the rivers yet. "
            "Run placed = gaugelink.place(your_table) first, and use placed here."
        )
    tables.check_unique(tables.text(frame["gauge"]))
    return pd.DataFrame(
        {
            "gauge": tables.text(frame["gauge"]),
            "name": tables.text_or_empty(frame, "name"),
            "agency": tables.text_or_empty(frame, "agency"),
            "site": tables.text(frame["site"]),
            **{
                column: pd.to_numeric(frame[column]).to_numpy(float, na_value=np.nan)
                for column in ("drains_km2", "km_to_mouth", "branch_first", "branch_last")
            },
            "sure": tables.text(frame["sure"]),
            "why": tables.text(frame["why"]),
        }
    )


@dataclass
class _Sites:
    """The sites that are on a river and both ends of every split, from the river ends up.

    The rows upstream of row ``i`` are those from ``i + 1`` up to ``end[i]``, which isn't
    included. Going over to another branch isn't counted there, see :func:`_distances`.
    """

    site: np.ndarray  # "" for the ends of a split
    km: np.ndarray  # to the end of the river
    end: np.ndarray
    next: np.ndarray  # row of the next one downstream, or -1
    leaves: np.ndarray  # for each split, the row where its branch leaves the river
    starts: np.ndarray  # and the row where the branch starts
    branch: np.ndarray  # name of the branch that a row is on, or ""


def _sites(gauges: pd.DataFrame) -> _Sites:
    on_river = gauges[gauges.branch_first.notna()]
    on_river = on_river.assign(surest=on_river.sure.map(_SUREST))
    on_river = on_river.sort_values(["surest", "gauge"]).drop_duplicates("site")
    splits = branches.known()
    count = len(splits)
    rows = pd.DataFrame(
        {
            "site": [*on_river.site, *[""] * (2 * count)],
            "first": [*on_river.branch_first, *splits.leaves_first, *splits.starts_first],
            "last": [*on_river.branch_last, *splits.leaves_last, *splits.starts_first],
            "km": [*on_river.km_to_mouth, *splits.leaves_km, *splits.starts_km],
        }
    )
    # A range with nothing in it means the missing bit above a piece of river. Twice the
    # numbers leave an odd one free for it, between the piece itself and its side streams.
    missing_bit = rows["first"] == rows["last"]
    rows["from"] = 2 * rows["first"] + missing_bit
    rows["to"] = np.where(missing_bit, rows["from"] + 1, 2 * rows["last"])
    # Nothing is above the start of a branch, and a gauge right at a split is above the split.
    rows["order"] = rows.km.mask(rows.index >= len(on_river) + count, np.inf)
    rows["gauged"] = rows.site != ""
    by = ["from", "order", "gauged", "site"]
    rows = rows.sort_values(by, ascending=[True, True, True, False])

    end = np.searchsorted(rows["from"], rows["to"])
    following, below = [], []
    for row, stop in enumerate(end.tolist()):
        while below and end[below[-1]] <= row:
            below.pop()
        following.append(below[-1] if below else -1)
        below.append(row)
    position = np.argsort(rows.index.to_numpy())[len(on_river) :]
    sites = _Sites(
        site=rows.site.to_numpy(object),
        km=rows.km.to_numpy(float),
        end=end,
        next=np.array(following, dtype=int),
        leaves=position[:count],
        starts=position[count:],
        branch=np.full(len(rows), "", dtype=object),
    )
    # Going down a river, the numbers get smaller. Of two branches, the first in the list counts.
    numbers = rows["from"].to_numpy()
    for name, start, last in reversed(list(zip(splits.branch, sites.starts, splits.ends_first))):
        below = _down(sites, start)
        sites.branch[below[numbers[below] >= 2 * last]] = name
    return sites


def _down(sites: _Sites, row: int) -> np.ndarray:
    """A row and all rows down the river from it, without changing to another branch."""
    return np.append(np.flatnonzero(sites.end[:row] > row), row)


def _up(sites: _Sites, row: int) -> np.ndarray:
    """A row and all rows up the river from it, without changing to another branch."""
    return np.arange(row, sites.end[row])


def _distances(sites: _Sites, here: int, down: bool) -> np.ndarray:
    """How far each row is from ``here``, down or up the river. Infinite for the others.

    Where several ways lead to a gauge, the one that changes branches least often counts, and
    of those the shortest. So the distance between two gauges is the same down and up.
    """
    walk = _down if down else _up
    before, after = (sites.leaves, sites.starts) if down else (sites.starts, sites.leaves)
    km = np.full(len(sites.km), np.inf)
    rows = walk(sites, here)
    km[rows] = np.abs(sites.km[rows] - sites.km[here])
    done = np.zeros(len(before), dtype=bool)
    while (reached := np.isfinite(km[before]) & ~done).any():
        beyond = np.full(len(km), np.inf)
        for start, end in zip(before[reached], after[reached]):
            rows = walk(sites, end)
            way = km[start] + np.abs(sites.km[rows] - sites.km[end])
            beyond[rows] = np.minimum(beyond[rows], way)
        km = np.where(np.isfinite(km), km, beyond)
        done |= reached
    km[here] = np.inf
    return km


def _next_sites(sites: _Sites, here: int) -> dict[int, float]:
    """The row of the next site down the river, with its distance. Where the river splits
    before that, the next site on each branch, the one on the river itself first."""
    best, ways = {}, [(0, 0.0, here)]
    while ways:
        changes, km, row = heappop(ways)
        if row in best:
            continue
        best[row] = km
        if sites.site[row] and row != here:
            continue
        below = sites.next[row]
        if below >= 0:
            heappush(ways, (changes, km + sites.km[row] - sites.km[below], below))
        if not sites.site[row]:
            for start in sites.starts[sites.leaves == row]:
                heappush(ways, (changes + 1, km, start))
    return {row: km for row, km in best.items() if sites.site[row] and row != here}


def _find(gauges: pd.DataFrame, sites: _Sites, gauge) -> int:
    """The row in ``sites`` of the gauge the user asks for."""
    asked = tables.text(pd.Series([gauge]))[0]
    row = gauges[gauges.gauge == asked]
    if row.empty:
        raise ValueError(f"There is no gauge {asked!r} in this table.{_hint(asked, gauges)}")
    if row.branch_first.isna().all():
        raise ValueError(f"The gauge {asked!r} isn't on any river: {row.why.iloc[0]}.")
    return int(np.flatnonzero(sites.site == row.site.iloc[0])[0])


def _hint(asked: str, gauges: pd.DataFrame) -> str:
    """The gauges that the user may have meant, by id or by name."""
    if gauges.empty:
        return " It is empty."
    asked = asked.lower()
    words = [(word.lower(), row) for c in ("gauge", "name") for row, word in enumerate(gauges[c])]
    close = sorted((len(word), row) for word, row in words if asked and asked in word)
    rows = [row for _, row in close]
    if asked and not rows:
        similar = get_close_matches(asked, {word for word, _ in words})
        rows = [row for best in similar for word, row in words if word == best]
    ids, names = gauges.gauge.tolist(), gauges["name"].tolist()
    if not rows:
        return f" Its gauges are called {ids[0]!r}, for example."
    three = [f"{ids[r]!r} ({names[r]})" if names[r] else repr(ids[r]) for r in dict.fromkeys(rows)]
    return f" Did you mean {' or '.join(three[:3])}?"


def _list(gauges: pd.DataFrame, sites: _Sites, km: np.ndarray, rows: np.ndarray) -> pd.DataFrame:
    """The gauges at some rows of ``sites``, nearest first."""
    rows = rows[sites.site[rows] != ""]
    found = pd.DataFrame(
        {
            "site": sites.site[rows],
            "km": km[rows].round(2),
            "branch": sites.branch[rows],
            "order": range(len(rows)),
        }
    )
    found = found.merge(gauges[gauges.branch_first.notna()], on="site")
    found = found.sort_values(["km", "order", "gauge"], ignore_index=True)
    return found[["km", "gauge", "name", "agency", "site", "drains_km2", "sure", "branch"]]
