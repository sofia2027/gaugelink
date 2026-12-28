"""Reading the table of gauges the user gives. No network access here."""

from __future__ import annotations

import os
from dataclasses import dataclass

import geopandas as gpd
import numpy as np
import pandas as pd

from . import names

#: What a column may be called, in upper or lower case. The first match wins.
NAMES = {
    "id": ("gauge", "station_id", "gauge_id", "id"),
    "lat": ("latitude", "lat"),
    "lon": ("longitude", "lon", "lng"),
    "agency": ("provider_id", "agency"),
    "name": ("station_name", "name"),
    "river": ("water_body_name", "river", "river_name"),
    "area": ("drainage_area_km2", "area_km2"),
}

#: The columns that place() adds.
NEW = (
    "gauge",
    "river_id",
    "river_lat",
    "river_lon",
    "km_to_river",
    "km_to_mouth",
    "drains_km2",
    "drains_from",
    "sure",
    "why",
    "site",
    "branch_first",
    "branch_last",
)

#: More than any river drains: the Amazon has about 6 million km2.
LARGEST_AREA_KM2 = 7_000_000


@dataclass
class Gauges:
    """The user's table, and what gaugelink understood from it, row by row."""

    frame: pd.DataFrame  # the user's own columns
    ids: np.ndarray
    agency: np.ndarray  # "" when unknown, like the name
    name: np.ndarray
    river: np.ndarray  # small letters, without words such as "river"
    lat: np.ndarray  # missing when there is a problem
    lon: np.ndarray
    area: np.ndarray  # published drainage area in km2, or missing
    problem: np.ndarray  # why the position can't be used, or ""
    note: np.ndarray  # about a published area that was ignored, or ""


def read(table) -> Gauges:
    """Understand a table of gauges, or explain what is wrong with it."""
    frame = to_pandas(table)
    if "branch_first" in frame:  # it came out of place(): work the results out again
        old = [c for c in NEW if c in frame and c != "gauge"]
        frame = frame.drop(columns=old)
        if not isinstance(frame, gpd.GeoDataFrame):
            frame = frame.drop(columns="geometry", errors="ignore")
    _check_names(frame)

    column = find(frame, "id")
    ids = text(frame[column])
    if (ids == "").any():
        rows = np.flatnonzero(ids == "")
        raise ValueError(
            f"{len(rows)} of the {len(ids)} gauges have no id in the column {column!r} "
            f"(the first one is in row {rows[0] + 1}). Every gauge needs its own id."
        )
    agency = text_or_empty(frame, "agency")
    if str(column).strip().lower() != "gauge":
        ids = np.array([f"{a}:{i}" if a else i for a, i in zip(agency, ids)], dtype=object)
    check_unique(ids)

    lat, lon, problem = positions(frame)
    area, note = _areas(frame)
    name = text_or_empty(frame, "name")
    river = names.read(text_or_empty(frame, "river"), name)
    return Gauges(frame, ids, agency, name, river, lat, lon, area, problem, note)


def to_pandas(table) -> pd.DataFrame:
    """A pandas copy of a pandas, GeoPandas or Polars table, or of a CSV file."""
    if isinstance(table, pd.DataFrame):
        return table.copy()
    if isinstance(table, (str, os.PathLike)):
        try:
            return _read_csv(table)
        except UnicodeDecodeError:
            raise ValueError(
                f"Can't read the letters in {os.fspath(table)}. Save the file as UTF-8. In Excel, "
                "that is the file type 'CSV UTF-8'."
            ) from None
    if type(table).__module__.partition(".")[0] == "polars" and hasattr(table, "to_dict"):
        # Its own to_pandas() needs pyarrow, which many people don't have.
        return pd.DataFrame(table.to_dict(as_series=False))
    raise TypeError(
        "Give a table (pandas, GeoPandas or Polars) or the path of a CSV file, "
        f"not {type(table).__name__}."
    )


def _read_csv(path) -> pd.DataFrame:
    style = {}
    header = pd.read_csv(path, nrows=0)
    if len(header.columns) == 1 and ";" in header.columns[0]:
        # Excel writes CSV files like this where a comma is the decimal sign.
        style = {"sep": ";", "decimal": ","}
        header = pd.read_csv(path, nrows=0, **style)
    # As numbers, ids such as 05114000 would lose their zeros.
    ids = {c: str for c in header if c.strip().lower() in (*NAMES["id"], "site")}
    return pd.read_csv(path, dtype=ids, **style)


def find(frame: pd.DataFrame, role: str):
    """The user's column for a role in NAMES, or None."""
    columns: dict = {}
    for column in frame.columns:
        columns.setdefault(str(column).strip().lower(), column)
    return next((columns[n] for n in NAMES[role] if n in columns), None)


def text(values: pd.Series) -> np.ndarray:
    """Values as text without spaces around them. Missing values become ""."""
    out = np.empty(len(values), dtype=object)
    for i, value in enumerate(values.tolist()):
        if pd.isna(value):
            out[i] = ""
        elif isinstance(value, float) and value.is_integer():
            out[i] = str(int(value))
        else:
            out[i] = str(value).strip()
    return out


def text_or_empty(frame: pd.DataFrame, role: str) -> np.ndarray:
    """The user's column for a role in NAMES as text, or "" everywhere without one."""
    column = find(frame, role)
    if column is None:
        return np.full(len(frame), "", dtype=object)
    return text(frame[column])


def _check_names(frame: pd.DataFrame) -> None:
    twice = frame.columns[frame.columns.duplicated()]
    if len(twice):
        raise ValueError(f"This table has two columns called {twice[0]!r}. Please rename one.")
    taken = [c for c in NEW if c in frame and c != "gauge"]
    if "geometry" in frame and not isinstance(frame, gpd.GeoDataFrame):
        taken.append("geometry")
    if taken:
        raise ValueError(
            f"Your table already has a column called {', '.join(map(repr, taken))}, and "
            "gaugelink needs that name for its results. Please rename yours first."
        )
    needed = ["id", "lat", "lon"]
    if isinstance(frame, gpd.GeoDataFrame) and not (find(frame, "lat") and find(frame, "lon")):
        needed = ["id"]
    for role in needed:
        if find(frame, role) is None:
            raise ValueError(
                f"This table has no column for the {_ROLES[role]}. It can be called "
                f"{' or '.join(NAMES[role])}. "
                f"Found: {', '.join(map(str, frame.columns)) or 'no columns at all'}."
            )


_ROLES = {"id": "id of each gauge", "lat": "latitude", "lon": "longitude"}


def check_unique(ids: np.ndarray) -> None:
    """Stop when an id appears more than once."""
    ids = pd.Series(ids, dtype=object)
    twice = ids[ids.duplicated()].unique()
    if len(twice):
        more = f" and {len(twice) - 5} more" if len(twice) > 5 else ""
        raise ValueError(
            f"These ids appear more than once: {', '.join(twice[:5])}{more}. "
            "Every gauge needs its own id."
        )


def positions(frame: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Latitude, longitude, and what is wrong with them, row by row."""
    problem = np.full(len(frame), "", dtype=object)
    columns = [find(frame, "lat"), find(frame, "lon")]
    if None in columns:
        points = frame.geometry
        if not points.dropna().geom_type.eq("Point").all():
            raise ValueError(
                "The shapes in this table aren't all points. Give points, or columns "
                "with latitude and longitude."
            )
        if points.crs is not None:
            points = points.to_crs(4326)
        lat, lon = points.y.to_numpy(float), points.x.to_numpy(float)
    else:
        lat, lon = (numbers(frame[c]) for c in columns)
        for column, parsed in zip(columns, (lat, lon)):
            words = text(frame[column])
            for i in np.flatnonzero(np.isnan(parsed) & (words != "")):
                problem[i] = f"position {words[i]!r} isn't a number"
    missing = np.isnan(lat) | np.isnan(lon)
    problem[missing & (problem == "")] = "no position given"
    problem[~missing & ((np.abs(lat) > 90) | (np.abs(lon) > 180))] = "position isn't on Earth"
    bad = problem != ""
    return np.where(bad, np.nan, lat), np.where(bad, np.nan, lon), problem


def _areas(frame: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    note = np.full(len(frame), "", dtype=object)
    column = find(frame, "area")
    if column is None:
        return np.full(len(frame), np.nan), note
    area, words = numbers(frame[column]), text(frame[column])
    wrong = np.isnan(area) & (words != "")
    wrong |= (area < 0) | (area > LARGEST_AREA_KM2)
    for i in np.flatnonzero(area > 88):
        wrong[i] |= _is_filler(area[i])
    for i in np.flatnonzero(wrong):
        note[i] = f"published area {words[i]} ignored"
    return np.where(wrong | (area == 0), np.nan, area), note


def _is_filler(area: float) -> bool:
    """9999, 88888.88 and the like stand for "unknown" in some lists."""
    digits = f"{area:.2f}".rstrip("0").rstrip(".").replace(".", "")
    return len(digits) >= 4 and set(digits) in ({"8"}, {"9"})


def numbers(values: pd.Series) -> np.ndarray:
    """Values as numbers. What is missing or no number becomes missing."""
    return pd.to_numeric(values, errors="coerce").to_numpy(dtype=float, na_value=np.nan)
