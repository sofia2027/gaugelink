"""Walking up and down the rivers, using nothing but a table that place() made.

All listings of one gauge share one place on the river, that of the surest listing.
Otherwise a gauge that lies between two listings of another one would be both upstream
and downstream of it.
"""

from __future__ import annotations

from difflib import get_close_matches
from itertools import combinations

import geopandas as gpd
import numpy as np
import pandas as pd

from . import tables
from .rivers import KM_PER_DEGREE

_NEEDED = ("gauge", "site", "km_to_mouth", "drains_km2", "sure", "why", "branch_first", "branch_last")
_SUREST = {"high": 0, "middle": 1, "low": 2}


def downstream(placed, gauge) -> pd.DataFrame:
    """The gauges down the river from one gauge, nearest first.

    ``placed`` is a table that came out of :func:`place`, or part of one. ``gauge`` is an id
    from its column ``gauge``. ``km`` is the distance along the river. Other listings of the
    same gauge are left out.
    """
    gauges = _gauges(placed)
    sites = _sites(gauges)
    here = _find(gauges, sites, gauge)
    below = np.flatnonzero(sites.end[:here] > here)[::-1]
    return _list(gauges, sites, here, below)


def upstream(placed, gauge) -> pd.DataFrame:
    """The gauges up the river from one gauge and on all its side rivers, nearest first.

    Works like :func:`downstream`. ``direct`` tells whether there is no other gauge in
    between.
    """
    gauges = _gauges(placed)
    sites = _sites(gauges)
    here = _find(gauges, sites, gauge)
    above = np.arange(here + 1, sites.end[here])
    found = _list(gauges, sites, here, above)
    direct = sites.site[above[sites.next[above].to_numpy() == here]]
    return found.assign(direct=found.site.isin(direct))


def links(placed) -> pd.DataFrame:
    """The next gauge downstream, for every gauge that is on a river.

    ``next_site`` is empty for the last gauge on a river. ``km`` is the distance along the
    river between the two.
    """
    gauges = _gauges(placed)
    sites = _sites(gauges)
    on_river = gauges[gauges.branch_first.notna()]
    row = pd.Index(sites.site).get_indexer(on_river.site)
    following = sites.next.to_numpy()[row]
    km = sites.km.to_numpy()
    last = following < 0
    return pd.DataFrame(
        {
            "gauge": on_river.gauge.to_numpy(),
            "site": on_river.site.to_numpy(),
            "next_site": np.where(last, None, sites.site.to_numpy(object)[following]),
            "km": np.where(last, np.nan, km[row] - km[following]).round(2),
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


def _sites(gauges: pd.DataFrame) -> pd.DataFrame:
    """One row per site that is on a river, from the river ends up.

    The sites upstream of row ``i`` are the rows from ``i + 1`` up to ``end``, which isn't
    included. ``next`` is the row of the next site downstream, or -1.
    """
    sites = gauges[gauges.branch_first.notna()]
    sites = sites.assign(surest=sites.sure.map(_SUREST)).sort_values(["surest", "gauge"])
    sites = sites.drop_duplicates("site").sort_values(
        ["branch_first", "km_to_mouth", "site"], ascending=[True, True, False]
    )
    end = np.searchsorted(sites.branch_first, sites.branch_last).tolist()
    following, below = [], []
    for row in range(len(end)):
        while below and end[below[-1]] <= row:
            below.pop()
        following.append(below[-1] if below else -1)
        below.append(row)
    return pd.DataFrame(
        {
            "site": sites.site.to_numpy(),
            "km": sites.km_to_mouth.to_numpy(),
            "end": np.array(end, dtype=int),
            "next": np.array(following, dtype=int),
        }
    )


def _find(gauges: pd.DataFrame, sites: pd.DataFrame, gauge) -> int:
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


def _list(gauges: pd.DataFrame, sites: pd.DataFrame, here: int, rows: np.ndarray) -> pd.DataFrame:
    """The gauges at some rows of ``sites``, with their distance from ``here``."""
    found = sites.iloc[rows]
    found = pd.DataFrame(
        {
            "site": found.site.to_numpy(),
            "km": (found.km - sites.km[here]).abs().round(2).to_numpy(),
            "order": range(len(rows)),
        }
    )
    found = found.merge(gauges[gauges.branch_first.notna()], on="site")
    found = found.sort_values(["km", "order", "gauge"], ignore_index=True)
    return found[["km", "gauge", "name", "agency", "site", "drains_km2", "sure"]]
