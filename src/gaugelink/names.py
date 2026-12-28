"""River names: reading them, and finding the gauges that share one. No river map here."""

from __future__ import annotations

import re
import unicodedata

import numpy as np
import pandas as pd

from .rivers import KM_PER_DEGREE

#: A gauge asks this many others with the same river name, the closest ones.
ASKED = 6
#: Closer than this it may be the same gauge in the list twice, and then both can be wrong.
NOT_CLOSER_KM = 1.0
NOT_FURTHER_KM = 100.0

_RIVER = frozenset("river r rv riv rio riviere".split())
_CREEK = frozenset("creek ck crk cr c".split())
_SMALL = frozenset("the of le la les l de du des do da dos das del d".split())
_TRIBUTARY = frozenset("tributary trib trb tr unnamed".split())
#: After the name of a river, these mean that the water has left it.
_CANAL = frozenset(
    "canal canals diversion div ditch drain flume conduit feeder lateral aqueduct pipeline "
    "siphon tunnel bypass floodway spillway overflow".split()
)
#: What follows the river in the name of a gauge, in English, Spanish and French.
_PLACE = frozenset(
    "@ at near nr above abv ab below blw bel bl upstream downstream u/s d/s us ds "
    "en aguas antes despues a au aux".split()
)
#: The river map has hardly any canals, so all gauges on a canal can be on the same wrong
#: river. Swiss wells are called after the river next to them, "Rhein, Grundwasser".
_NO_RIVER = re.compile(r"\bcanale?\b|kana+l|grundwasser|^(unknown|none|null|nan)$")


def read(river: np.ndarray, gauge: np.ndarray) -> np.ndarray:
    """The river of each gauge as text to compare, or "" if nothing says it.

    ``river`` is the user's own column with rivers. Where it is empty, the river is read from
    the name of the ``gauge``.
    """
    found = [_from_column(r) or _from_gauge(g) for r, g in zip(river, gauge)]
    out = np.empty(len(found), dtype=object)
    out[:] = ["" if len(name) < 2 or _NO_RIVER.search(name) else name for name in found]
    return out


def namesakes(river, ids, lat, lon) -> tuple[np.ndarray, np.ndarray]:
    """Pairs of rows: a gauge, and another one on a river of the same name.

    Each gauge has up to ``ASKED`` of them, the closest ones.
    """
    gauge, other = [np.empty(0, dtype=int)], [np.empty(0, dtype=int)]
    use = np.flatnonzero((river != "") & ~np.isnan(lat))
    # The ids decide between equals, so that the order of the rows makes no difference.
    use = use[np.argsort(ids[use], kind="stable")]
    for rows in pd.Series(use).groupby(river[use]):
        rows = rows[1].to_numpy()
        # In parts, so that a name that thousands of gauges share doesn't fill the memory.
        for part in np.array_split(rows, len(rows) ** 2 // 10_000_000 + 1):
            east = (lon[part][:, None] - lon[rows]) * np.cos(np.radians(lat[part]))[:, None]
            km = KM_PER_DEGREE * np.hypot(east, lat[part][:, None] - lat[rows])
            km[(km < NOT_CLOSER_KM) | (km > NOT_FURTHER_KM)] = np.inf
            closest = np.argsort(km, axis=1, kind="stable")[:, :ASKED]
            i, j = np.nonzero(np.isfinite(np.take_along_axis(km, closest, axis=1)))
            gauge.append(part[i])
            other.append(rows[closest[i, j]])
    return np.concatenate(gauge), np.concatenate(other)


def plain(text: str) -> str:
    """Small letters without accents."""
    letters = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in letters if not unicodedata.combining(c))


def _from_column(river: str) -> str:
    """ "River Medway" and "Medway (tidal)" are both "medway"."""
    words = re.findall(r"[^\W_]+", re.sub(r"\(.*?\)", " ", plain(river)))
    return " ".join("creek" if w in _CREEK else w for w in words if w not in _RIVER | _SMALL)


def _from_gauge(name: str) -> str:
    """The river in "MURRAY @ ALBURY", "Burdekin_R Clare B" or "RIO ITATA EN GENERAL CRUZ".

    A word for a river or a place has to show that this is one. "Old Theda" gives "".
    """
    start = re.split(r"[,(\[:]|\s[-–]\s", plain(name))[0]
    river, complete, sure = [], False, False
    for word in re.findall(r"[ud]/s\b|[^\W_]+|@", start):
        if word in _PLACE:
            if river:
                sure = True
                break
        elif word in _TRIBUTARY or (complete and word in _CANAL):
            return ""  # another stream, named after this river
        elif complete:
            continue
        elif word in _RIVER:
            sure, complete = True, bool(river)
        elif word in _CREEK and river:
            river.append("creek")
            sure = complete = True
        elif word not in _SMALL:
            river.append(word)
    return " ".join(river) if sure else ""
