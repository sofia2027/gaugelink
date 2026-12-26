"""Comparing two daily flow records of one gauge."""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import tables

#: Days when both rivers carry less than this (m3/s) say nothing about the records.
LEAST_FLOW = 0.05
LEAST_DAYS = 30
#: Share of days that must agree, and what moving a record must add to that share.
ENOUGH = 0.9
MUCH_BETTER = 0.2
#: Days to move the second record by. Positive: it is late.
MOVES = (1, -1, 2, -2, 3, -3)

_COLUMNS = {
    "year": int,
    "days": int,
    "agree": float,
    "agree_shifted": float,
    "shift": int,
    "verdict": object,
}


def compare(a, b, tolerance: float = 0.02) -> pd.DataFrame:
    """Do two daily flow records agree? One answer per calendar year.

    Parameters
    ----------
    a, b
        Two records in the same unit. Each is a pandas Series with dates as its index, a
        table with the columns ``time`` (or ``date``) and ``value``, or the path of a CSV
        file with these columns.
    tolerance
        Two values agree when they differ by at most this share of the larger one.

    Returns
    -------
    pandas.DataFrame
        One row per year in which both records have values:

        ``days``
            Days that were compared. Days when both are under 0.05 m³/s are left out.
        ``agree``
            Share of these days on which both agree.
        ``agree_shifted``
            The same after moving ``b`` by 1 to 3 days, whichever fits best.
        ``shift``
            By how many days ``b`` is late (positive) or early (negative), else 0.
        ``verdict``
            ``same``, ``b is 1 day late`` (or 2, 3, or ``early``), ``a = 35.3 × b``,
            ``different`` or ``too few days``.

    It finds that two records differ, not which one is right.
    """
    if not 0 <= tolerance < 1:
        raise ValueError(f"tolerance is a share, 0.02 means 2 percent. It can't be {tolerance}.")
    a, b = _record(a, "a"), _record(b, "b")
    years = sorted(set(a.index.intersection(b.index).year))
    if not years:
        return pd.DataFrame(columns=list(_COLUMNS)).astype(_COLUMNS)
    days = pd.date_range(min(a.index[0], b.index[0]), max(a.index[-1], b.index[-1]))
    a, b = a.reindex(days), b.reindex(days)
    later = {move: b.shift(-move).to_numpy() for move in (0, *MOVES)}
    a = a.to_numpy()
    rows = []
    for year in years:
        here = days.year == year
        rows.append((year, *_judge(a[here], {m: v[here] for m, v in later.items()}, tolerance)))
    return pd.DataFrame(rows, columns=list(_COLUMNS)).astype(_COLUMNS)


def _judge(a, b_moved: dict, tolerance: float) -> tuple[int, float, float, int, str]:
    """``days``, ``agree``, ``agree_shifted``, ``shift`` and ``verdict`` for one year."""
    b = b_moved[0]
    days, agree = _agree(a, b, tolerance)
    best, move = np.nan, 0
    for candidate in MOVES:
        enough_days, share = _agree(a, b_moved[candidate], tolerance)
        if enough_days >= LEAST_DAYS and not share <= best:
            best, move = share, candidate
    result = (days, round(agree, 3), round(best, 3))
    if days < LEAST_DAYS:
        return *result, 0, "too few days"
    if agree >= ENOUGH:
        return *result, 0, "same"
    if best >= ENOUGH and best - agree >= MUCH_BETTER:
        plural = "" if abs(move) == 1 else "s"
        return *result, move, f"b is {abs(move)} day{plural} {'late' if move > 0 else 'early'}"
    usable = ~np.isnan(a) & ~np.isnan(b) & (np.abs(b) >= LEAST_FLOW)
    factor = np.median(a[usable] / b[usable]) if usable.any() else 0
    if factor > 0 and _agree(a, factor * b, tolerance)[1] >= ENOUGH:
        return *result, 0, f"a = {factor:.3g} × b"
    return *result, 0, "different"


def _agree(a, b, tolerance: float) -> tuple[int, float]:
    """On how many days two records can be compared, and on which share they agree."""
    larger = np.maximum(np.abs(a), np.abs(b))
    use = larger >= LEAST_FLOW  # False where one is missing
    if not use.any():
        return 0, np.nan
    return int(use.sum()), float((np.abs(a - b)[use] <= tolerance * larger[use]).mean())


def _record(record, which: str) -> pd.Series:
    """One value per day, by date. ``which`` is what the user called it: a or b."""
    if isinstance(record, pd.Series):
        when, values = record.index, record
    else:
        frame = tables.to_pandas(record)
        columns = {str(column).strip().lower(): column for column in frame.columns}
        time = columns.get("time", columns.get("date"))
        if time is None or "value" not in columns:
            raise ValueError(
                f"{which} needs a column 'time' (or 'date') and a column 'value'. "
                f"Found: {', '.join(map(repr, frame.columns))}."
            )
        when, values = frame[time], frame[columns["value"]]

    numbers, words = tables.numbers(pd.Series(values)), tables.text(pd.Series(values))
    wrong = np.isnan(numbers) & (words != "")
    if wrong.any():
        raise ValueError(f"{which} has values that aren't numbers, such as {words[wrong][0]!r}.")
    use = np.isfinite(numbers)
    # The first ten characters are the date as it was written, whatever the time zone.
    written = pd.Series(np.asarray(when.astype(str), dtype=object)[use], dtype=object)
    dates = pd.to_datetime(written.str[:10], format="%Y-%m-%d", errors="coerce")
    if dates.isna().any():
        raise ValueError(
            f"{which} has dates that can't be read, such as {written[dates.isna()].iloc[0]!r}. "
            "They should look like 2016-01-31. A Series needs its dates as index."
        )
    if dates.duplicated().any():
        raise ValueError(
            f"{which} has more than one value on {dates[dates.duplicated()].iloc[0]:%Y-%m-%d}. "
            "compare() needs one value per day, from one gauge."
        )
    return pd.Series(numbers[use], index=pd.DatetimeIndex(dates)).sort_index()
