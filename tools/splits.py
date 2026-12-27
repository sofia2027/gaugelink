"""Fill in and check the list of splits, ``src/gaugelink/splits.csv``.

To add a split, write a new line with the first ten columns and run this:

    python tools/splits.py            # all regions
    python tools/splits.py europe     # one region

It loads the river map of each region (up to 108 MB, once), works out the numbers in the last
six columns, checks every split against the map, and saves the list.

Leave ``last_id`` empty when the branch keeps its name until it joins its river again, or until
the sea. The tool fills it in. Where the branch flows into another river before that, write
down the last piece above that place. The column "bigger river after" helps to find it. Where
the branch gives its name to the river that it joins, write down the last piece with that name.

Where two branches come together, the one that is first in the list gives its name to the rest.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyhydrosheds as hs

from gaugelink import branches, rivers

LIST = Path(__file__).parent.parent / "src" / "gaugelink" / "splits.csv"
IDS = ["river_id", "branch_id", "last_id"]


def main(regions: list[str]) -> int:
    words = pd.read_csv(LIST, dtype=str, keep_default_na=False)
    problems = []
    for region in regions or list(dict.fromkeys(words.region)):
        mine = words.region == region
        river_map = hs.rivers(region, progress=False)
        network = rivers.number(river_map)
        by_hand = read(words[mine], river_map, network)
        found = branches.locate(by_hand, river_map, network)
        words.loc[mine, "last_id"] = by_hand.last_id.astype(str)
        for column in branches.NUMBERS:
            style = "{:.3f}" if column.endswith("km") else "{}"
            words.loc[mine, column] = found[column].map(style.format)
        report = check(by_hand, found, river_map, network)
        print(f"\n{region}\n{report.drop(columns='problem').to_string(index=False)}")
        problems += [f"{b}: {p}" for b, p in zip(report.branch, report.problem) if p]
    words.to_csv(LIST, index=False, lineterminator="\n")
    print("\n" + ("\n".join(problems) or "No problems found."))
    return len(problems)


def read(words, river_map, network) -> pd.DataFrame:
    """The columns that are written by hand, with every ``last_id`` filled in."""
    by_hand = words[branches.BY_HAND].astype({"lat": float, "lon": float})
    by_hand[IDS] = by_hand[IDS].replace("", "0").astype(int)
    row, below = _rows(river_map)
    for i, split in by_hand.iterrows():
        leaves, start, last = row(split[IDS].to_numpy(int))
        if leaves < 0 or start < 0 or (last < 0 and split.last_id):
            sys.exit(f"{split.branch}: the map has no such piece of river")
        if rivers.near(river_map.iloc[[leaves]], np.array([split.lat]), np.array([split.lon])).empty:
            sys.exit(f"{split.branch}: the split is far away from the piece {split.river_id}")
        if not split.last_id:
            way, _ = _way(start, leaves, below, network)
            by_hand.loc[i, "last_id"] = river_map.HYRIV_ID.iloc[way[-1]]
    return by_hand


def check(by_hand, found, river_map, network) -> pd.DataFrame:
    """What the map says about each split, and what looks wrong."""
    numbered = pd.concat([by_hand, found[branches.NUMBERS]], axis=1)
    longer, _ = branches.add(river_map, network, numbered)
    drains = longer.UPLAND_SKM.to_numpy()
    own = river_map.UPLAND_SKM.to_numpy(float)
    catch = river_map.CATCH_SKM.to_numpy(float)
    ids = river_map.HYRIV_ID.to_numpy()
    row, below = _rows(river_map)
    lat, lon = by_hand.lat.to_numpy(), by_hand.lon.to_numpy()
    spots = rivers.near(river_map.iloc[found.leaves], lat, lon)
    off = spots[spots.row == spots.piece].set_index("row").km

    rows = []
    for i, split in enumerate(found.itertuples()):
        last = row([by_hand.last_id.iloc[i]])[0]
        way, joins = _way(split.starts, split.leaves, below, network, last)
        problem = []
        if joins and below[way[-1]] == split.leaves:
            problem.append("the branch flows back into the river above the split")
        if off[i] > 1:
            problem.append(f"the split is {off[i]:.1f} km from the river")
        if last not in way:
            problem.append("its last piece isn't on the way down from its first")
            last = way[-1]
        for piece in [*way[:: max(1, len(way) // 5)], way[-1]]:
            want = _land(piece, found, river_map, network)
            if abs(drains[piece] / want - 1) > 0.01:
                problem.append(f"drains {drains[piece]:,.0f} km2, but {want:,.0f} is right")
        named = way[: way.index(last) + 1]
        met = {p: own[n] - catch[n] - own[p] for p, n in zip(named, named[1:])}
        bigger = [f"{ids[p]} ({km2:,.0f} km2)" for p, km2 in met.items() if km2 > max(own[p], 200)]
        then = "joins again" if joins else "ends"
        rows.append(
            {
                "river": by_hand.river.iloc[i],
                "branch": by_hand.branch.iloc[i],
                "km2 at split": round(drains[len(river_map) + i]),
                "branch alone": round(own[last]),
                "gap km": round(split.km, 1),
                "km long": round(split.starts_km - network.km_below[last], 1),
                "then": then if last == way[-1] else "another river",
                "bigger river after": ", ".join(bigger),
                "problem": "; ".join(problem),
            }
        )
    return pd.DataFrame(rows)


def _rows(river_map):
    """Where in the map a piece is, and which one is below each of them (-1: none)."""
    row = pd.Index(river_map.HYRIV_ID).get_indexer
    return row, row(river_map.NEXT_DOWN)


def _way(start: int, leaves: int, below, network, last: int = -1) -> tuple[list[int], bool]:
    """The pieces from the start of a branch down to where it joins its river again or ends, and
    whether it joins. Further down when its ``last`` piece is below that place."""
    way = [start]
    while (following := below[way[-1]]) >= 0:
        if _is_above(network, leaves, following) and (last < 0 or last in way):
            return way, True
        way.append(following)
    return way, False


def _is_above(network, piece: int, other: int) -> bool:
    """Whether a piece is upstream of another one on the map, or the same."""
    return network.first[other] <= network.first[piece] < network.last[other]


def _land(piece: int, found, river_map, network) -> float:
    """The land that drains to a piece over every branch, added up piece by piece."""
    counted, passed, todo = np.zeros(len(river_map), dtype=bool), {}, [piece]
    while todo:
        above = _pieces_above(network, todo.pop())
        for split in found[above[found.starts] & ~found.index.isin(passed)].itertuples():
            passed[split.Index] = split
            todo.append(split.leaves)
        counted |= above
    catch = river_map.CATCH_SKM.to_numpy(float)
    # Of the piece that a branch leaves, only the part above the split counts, unless the
    # rest of its water gets here as well.
    parts = {}
    for split in passed.values():
        rest = [piece, *(s.leaves for s in passed.values() if s.leaves != split.leaves)]
        if not any(_is_above(network, split.leaves, other) for other in rest):
            parts[split.leaves] = max(parts.get(split.leaves, 0), split.along)
    return catch[counted].sum() - sum((1 - along) * catch[p] for p, along in parts.items())


def _pieces_above(network, piece: int) -> np.ndarray:
    return (network.first >= network.first[piece]) & (network.first < network.last[piece])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
