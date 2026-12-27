"""Fill in and check the list of splits, ``src/gaugelink/splits.csv``.

To add a split, write a new line with the first nine columns and run this:

    python tools/splits.py            # all regions
    python tools/splits.py europe     # one region

It loads the river map of each region (up to 108 MB, once), works out the numbers in the last
five columns, checks every split against the map, and saves the list. A split on a branch has to
come after the split that this branch starts with.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyhydrosheds as hs

from gaugelink import branches, rivers

LIST = Path(__file__).parent.parent / "src" / "gaugelink" / "splits.csv"


def main(regions: list[str]) -> int:
    words = pd.read_csv(LIST, dtype=str, keep_default_na=False)
    problems = []
    for region in regions or list(dict.fromkeys(words.region)):
        mine = words.region == region
        by_hand = words.loc[mine, branches.BY_HAND].astype(
            {"lat": float, "lon": float, "river_id": int, "branch_id": int}
        )
        river_map = hs.rivers(region, progress=False)
        network = rivers.number(river_map)
        unknown = by_hand[~by_hand[["river_id", "branch_id"]].isin(set(river_map.HYRIV_ID)).all(axis=1)]
        if len(unknown):
            sys.exit(f"{region}: no such piece of river for {', '.join(unknown.branch)}")
        found = branches.locate(by_hand, river_map, network)
        numbers = found[branches.NUMBERS]
        for column in numbers:
            style = "{:.3f}" if column.endswith("km") else "{}"
            words.loc[mine, column] = numbers[column].map(style.format)
        report = check(by_hand, found, river_map, network)
        print(f"\n{region}\n{report.drop(columns='problem').to_string(index=False)}")
        problems += [f"{b}: {p}" for b, p in zip(report.branch, report.problem) if p]
    words.to_csv(LIST, index=False, lineterminator="\n")
    print("\n" + ("\n".join(problems) or "No problems found."))
    return len(problems)


def check(by_hand, found, river_map, network) -> pd.DataFrame:
    """What the map says about each split, and what looks wrong."""
    numbered = pd.concat([by_hand, found[branches.NUMBERS]], axis=1)
    longer, _ = branches.add(river_map, network, numbered)
    drains = longer.UPLAND_SKM.to_numpy()
    own = river_map.UPLAND_SKM.to_numpy(float)
    row = pd.Index(river_map.HYRIV_ID).get_indexer
    below = row(river_map.NEXT_DOWN)
    lat, lon = by_hand.lat.to_numpy(), by_hand.lon.to_numpy()
    spots = rivers.near(river_map.iloc[found.leaves], lat, lon)
    off = spots[spots.row == spots.piece].set_index("row").km

    rows = []
    for i, split in enumerate(found.itertuples()):
        way = [split.starts]
        joins = False
        while below[way[-1]] >= 0 and not joins:
            joins = _is_above(network, split.leaves, below[way[-1]])
            if not joins:
                way.append(below[way[-1]])
        problem = []
        if joins and below[way[-1]] == split.leaves:
            problem.append("the branch flows back into the river above the split")
        if off[i] > 1:
            problem.append(f"the split is {off[i]:.1f} km from the river")
        for piece in (way[0], way[-1]):
            want = _land(piece, found, river_map, network)
            if abs(drains[piece] / want - 1) > 0.01:
                problem.append(f"drains {drains[piece]:,.0f} km2, but {want:,.0f} is right")
        rows.append(
            {
                "river": by_hand.river.iloc[i],
                "branch": by_hand.branch.iloc[i],
                "km2 at split": round(drains[len(river_map) + i]),
                "branch alone": round(own[way[-1]]),
                "gap km": round(split.km, 1),
                "km long": round(split.starts_km - network.km_below[way[-1]], 1),
                "then": "joins again" if joins else "ends",
                "problem": "; ".join(problem),
            }
        )
    return pd.DataFrame(rows)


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
