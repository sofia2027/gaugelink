"""How often is gaugelink right? Measured with RivRetrieve's list of river gauges.

    python accuracy.py size          # does the river have the right size?
    python accuracy.py names         # what do the names of the rivers change?
    python accuracy.py neighbours    # are gauges on the same river connected?
    python accuracy.py network       # double listings, distances, river mouths
    python accuracy.py speed         # all gauges of Europe

Each part takes one to four minutes, and they can run at the same time. The first time, this
downloads the river maps of all regions (555 MB). It needs Python 3.13 and

    pip install gaugelink rivretrieve
"""

import sys
import time

import numpy as np
import pandas as pd
import rivretrieve as rr

import gaugelink as gl

SURE = ["high", "middle", "low"]
#: Many names of gauges start with the river, so these are hidden together.
RIVER_NAMES = ["water_body_name", "station_name"]


def gauge_list(provider=None, extra=False) -> pd.DataFrame:
    """RivRetrieve's list, which comes packed inside it. ``extra``: columns of one agency."""
    gauges = rr.metadata(rr.find(provider=provider), extra=extra)
    gauges = pd.DataFrame(gauges.to_dict(as_series=False))
    return gauges[gauges.latitude.notna() & gauges.longitude.notna()].reset_index(drop=True)


def agency_field(provider, field) -> pd.Series:
    """A column that only this agency has, by gauge."""
    gauges = gauge_list(provider, extra=[field])
    return gauges[field].set_axis(provider + ":" + gauges.station_id)


def published_areas(gauges) -> pd.Series:
    """The published drainage areas that are good enough for a test, by gauge."""
    area = gauges.drainage_area_km2.astype(float)
    area = area.set_axis(gauges.provider_id + ":" + gauges.station_id)
    # RivRetrieve has no areas for Brazil, but the agency has.
    brazil = agency_field("br_ana", "Area_Drenagem").str.replace(",", ".")
    area = area.fillna(pd.to_numeric(brazil, errors="coerce").reindex(area.index))
    # The areas of this Argentine list are unreliable, and 9999 and the like mean "unknown".
    area = area[~area.index.str.startswith("ar_snih:")]
    filler = area.round(2).astype(str).str.fullmatch(r"(9+\.?9*|8+\.?8*)(\.0)?")
    return area[area.between(50, 7e6) & ~(filler & (area >= 8888))]


def by_label(sure, right) -> str:
    """For example: high 90.0% of 25,067 | middle ..."""
    groups = pd.Series(np.asarray(right)).groupby(np.asarray(sure))
    parts = {label: f"{label} {v.mean():.1%} of {len(v):,}" for label, v in groups}
    return " | ".join(parts[label] for label in SURE if label in parts)


def size():
    """Hide the published areas, place all gauges, then compare the areas with the map's."""
    gauges = gauge_list()
    area = published_areas(gauges)
    placed = gl.place(gauges.drop(columns="drainage_area_km2"))
    found = placed.set_index("gauge").loc[area.index]
    found = found[found.sure != "none"]
    ratio = found.drains_km2 / area.loc[found.index]
    print("Right size:", by_label(found.sure, ratio.between(1 / 1.2, 1.2)))


def names():
    """Hide the published areas, and place all gauges without and with the river names."""
    gauges = gauge_list()
    area = published_areas(gauges)
    gauges = gauges.drop(columns="drainage_area_km2")
    before = gl.place(gauges.drop(columns=RIVER_NAMES)).set_index("gauge").loc[area.index]
    after = gl.place(gauges).set_index("gauge").loc[area.index]
    # By which factor the size is off, as a logarithm. Missing without a river.
    off_before, off = (np.log(p.drains_km2 / area).abs() for p in (before, after))
    moved = off_before.notna() & (before.river_id != after.river_id)
    new = off_before.isna() & off.notna()
    print(
        f"Moved by the names: {moved.sum():,} gauges, right size "
        f"{np.mean(off_before[moved] <= np.log(1.2)):.0%} before, "
        f"{np.mean(off[moved] <= np.log(1.2)):.0%} after; "
        f"{np.sum(off_before[moved] - off[moved] > np.log(3))} much better, "
        f"{np.sum(off[moved] - off_before[moved] > np.log(3))} much worse"
    )
    print(
        f"On a river because of the names: {new.sum():,} gauges, right size "
        f"{np.mean(off[new] <= np.log(1.2)):.0%}"
    )


def neighbours():
    """Hide the names of the rivers, place all gauges, then compare who has the same name."""
    gauges = gauge_list()
    placed = gl.place(gauges.drop(columns=RIVER_NAMES))
    connected(placed.assign(water_body_name=gauges.water_body_name))


def network():
    """Place all gauges the normal way, and check them against what the agencies know."""
    gauges = gauge_list()
    placed = gl.place(gauges)
    share = placed.sure.value_counts(normalize=True)
    print("Labels:", ", ".join(f"{k} {share[k]:.1%}" for k in [*SURE, "none"]), f"of {len(placed):,}")
    double_listings(placed)
    german_distances(placed)
    river_mouths(placed)


def connected(placed):
    """Each gauge with the closest other one, 2 to 30 km away, that has the same agency and
    the same river name. Is one of them downstream of the other?"""
    named = placed.assign(river=placed.water_body_name.fillna("").str.strip().str.lower())
    named = named[(named.sure != "none") & (named.river.str.len() > 3)].reset_index(drop=True)
    pairs = set()
    for rows in named.groupby(["provider_id", "river"]).indices.values():
        lat, lon = named.latitude.to_numpy()[rows], named.longitude.to_numpy()[rows]
        east = (lon[:, None] - lon) * np.cos(np.radians(lat))[:, None]
        km = 111.195 * np.hypot(east, lat[:, None] - lat)
        km[(km < 2) | (km > 30)] = np.inf
        near = km.argmin(axis=1)
        for i in np.flatnonzero(np.isfinite(km.min(axis=1))):
            pairs.add(tuple(sorted((rows[i], rows[near[i]]))))
    a, b = (named.iloc[list(i)].reset_index(drop=True) for i in zip(*pairs))
    a_above_b = (b.branch_first <= a.branch_first) & (a.branch_first < b.branch_last)
    b_above_a = (a.branch_first <= b.branch_first) & (b.branch_first < a.branch_last)
    right = (a_above_b | b_above_a).to_numpy()
    # These numbers alone don't show the way over a split.
    for i in np.flatnonzero(~right):
        right[i] = gl.links(pd.concat([a.iloc[[i]], b.iloc[[i]]])).next_site.notna().any()
    # A pair is as sure as the less sure of the two.
    sure = [max(pair, key=SURE.index) for pair in zip(a.sure, b.sure)]
    print("Connected:", by_label(sure, right), f"| {a.provider_id.nunique()} agencies")


def double_listings(placed):
    """French and British lists tell which gauge of another list is the same one."""
    twins = gl.twins(placed)
    found = set(zip(twins.gauge_a, twins.gauge_b)) | set(zip(twins.gauge_b, twins.gauge_a))
    here = set(placed.gauge)
    france = [("fr_hubeau:" + s, "fr_hydroportail:" + s) for s in placed.station_id]
    britain = agency_field("uk_ea", "nrfaStationID").dropna().astype(str)
    britain = [(g, "uk_nrfa:" + s.removesuffix(".0")) for g, s in britain.items()]
    for country, known in (("France", dict(france)), ("Britain", dict(britain))):
        there = [pair for pair in known.items() if here.issuperset(pair)]
        share = np.mean([pair in found for pair in there])
        other_list = there[0][1].partition(":")[0]
        wrong = sum(
            known.get(a, b) != b for a, b in found if a in known and b.startswith(other_list + ":")
        )
        print(f"Twins, {country}: {share:.1%} of {len(there):,} found, {wrong} wrong")


def german_distances(placed):
    """Between gauges at least 10 km apart, against the official kilometres of the rivers."""
    official = pd.to_numeric(agency_field("de_pegelonline", "km"), errors="coerce")
    gauges = placed[(placed.provider_id == "de_pegelonline") & (placed.sure != "none")]
    gauges = gauges.assign(official=gauges.gauge.map(official)).dropna(subset="official")
    gauges = gauges[~gauges.water_body_name.str.contains("KANAL|HAFEN|SEE|WATTENMEER", na=True)]
    stretches = []
    for name, river in gauges.groupby("water_body_name"):
        if len(river) < 3 or name in ("EMS", "WESER"):  # their official count starts twice
            continue
        river = river.sort_values("official").to_dict("records")
        last = river[0]
        for gauge in river[1:]:
            if gauge["official"] - last["official"] < 10:
                continue
            up, down = sorted((last, gauge), key=lambda g: -g["km_to_mouth"])
            if down["branch_first"] <= up["branch_first"] < down["branch_last"]:
                ours = up["km_to_mouth"] - down["km_to_mouth"]
                stretches.append((name, ours, gauge["official"] - last["official"]))
            last = gauge
    stretches = pd.DataFrame(stretches, columns=["river", "ours", "official"])
    ours, theirs = stretches.ours, stretches.official
    off = (ours / theirs - 1).abs()
    print(
        f"German distances: {len(off)} stretches, {ours.sum():,.0f} km against "
        f"{theirs.sum():,.0f} official ones; within 5% {np.mean(off <= 0.05):.0%}, "
        f"10% {np.mean(off <= 0.1):.0%}, 20% {np.mean(off <= 0.2):.0%}"
    )
    rivers = stretches.groupby("river").sum().query("official > 100")
    rivers = (rivers.ours / rivers.official - 1).sort_values()
    print("  By river:", ", ".join(f"{name} {v:+.0%}" for name, v in rivers.items()))


def river_mouths(placed):
    """The map ends the Elbe at Hamburg. Gauges further down must not come out as sure."""
    official = pd.to_numeric(agency_field("de_pegelonline", "km"), errors="coerce")
    km = placed.gauge.map(official)
    lower_elbe = (placed.water_body_name == "ELBE") & (km > 630)
    coast = placed.station_name.isin(["EMDEN NEUE SEESCHLEUSE", "BHV ALTER LEUCHTTURM"])
    german = placed.provider_id == "de_pegelonline"
    print("River mouths:", placed[german & (lower_elbe | coast)].sure.value_counts().to_dict())


def speed():
    """From the table to the answer, with the river map already on the computer."""
    gauges = gauge_list()
    placed = gl.place(gauges[gauges.latitude.between(34, 72) & gauges.longitude.between(-25, 45)])
    europe = gauges[gauges.station_id.isin(placed.station_id[placed.river_id.between(2e7, 3e7)])]
    start = time.perf_counter()
    gl.place(europe, region="europe")
    print(f"Speed: {len(europe):,} gauges in {time.perf_counter() - start:.0f} s")


if __name__ == "__main__":
    parts = {part.__name__: part for part in (size, names, neighbours, network, speed)}
    for name in sys.argv[1:] or parts:
        parts[name]()
