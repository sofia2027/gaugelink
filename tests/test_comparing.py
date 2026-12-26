from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import gaugelink as gl


def flow(first="2019-01-01", days=365):
    """Eleven values over and over, all of them at least 7 % apart.

    So the same record moved by 1 to 10 days agrees with itself on no day at all.
    """
    values = [10, 17, 12, 25, 14, 40, 11, 30, 20, 13, 35]
    when = pd.date_range(first, periods=days)
    return pd.Series([float(values[day % 11]) for day in range(days)], index=when)


def moved(record, days):
    """The same values with dates that are this many days later."""
    return record.set_axis(record.index + pd.Timedelta(days=days))


def only(result):
    assert len(result) == 1
    return result.iloc[0]


# The example in the guide


def test_the_souris_river():
    """The same values, but one day apart from 2017 to 2019."""
    file = Path(__file__).parents[1] / "examples" / "souris.csv"
    flows = pd.read_csv(file, index_col="date", parse_dates=True)
    found = gl.compare(flows.usa, flows.canada)
    late = "b is 1 day late"
    assert list(found.year) == [2016, 2017, 2018, 2019, 2020]
    assert list(found.days) == [366, 365, 365, 365, 336]
    assert list(found.agree) == [0.918, 0.403, 0.367, 0.392, 1]
    assert list(found.agree_shifted) == [0.263, 1, 1, 0.997, 0.407]
    assert list(found.verdict) == ["same", late, late, late, "same"]


# The verdicts


def test_equal_records_are_the_same():
    row = only(gl.compare(flow(), flow()))
    assert (row.year, row.days, row.agree, row["shift"], row.verdict) == (2019, 365, 1, 0, "same")


@pytest.mark.parametrize(
    ("days", "shift", "verdict"),
    [
        (1, 1, "b is 1 day late"),
        (3, 3, "b is 3 days late"),
        (-1, -1, "b is 1 day early"),
        (-2, -2, "b is 2 days early"),
        (4, 0, "different"),
    ],
)
def test_the_same_values_on_other_dates(days, shift, verdict):
    row = only(gl.compare(flow(days=300), moved(flow(days=300), days)))
    assert (row["shift"], row.verdict) == (shift, verdict)
    assert (row.agree_shifted == 1) == (shift != 0)


def test_every_year_has_its_own_verdict():
    first, second = flow("2018-01-01"), flow("2019-01-01")
    result = gl.compare(pd.concat([first, second]), pd.concat([first, moved(second, 1)]))
    assert list(result.year) == [2018, 2019]
    assert list(result.verdict) == ["same", "b is 1 day late"]


def test_another_unit_shows_as_a_factor():
    row = only(gl.compare(flow(), flow() / 35.3147))
    assert (row.verdict, row.agree, row["shift"]) == ("a = 35.3 × b", 0, 0)


def test_records_that_have_nothing_in_common():
    values = flow()
    row = only(gl.compare(values, values.set_axis(values.index[::-1])))
    assert row.verdict == "different" and row.agree < 0.2


@pytest.mark.parametrize(("days", "verdict"), [(29, "too few days"), (30, "same")])
def test_it_takes_30_days_in_common(days, verdict):
    row = only(gl.compare(flow(), flow(days=days)))
    assert (row.days, row.verdict) == (days, verdict)


@pytest.mark.parametrize(("wrong", "verdict"), [(10, "same"), (11, "different")])
def test_the_same_means_90_percent_of_the_days(wrong, verdict):
    a = flow(days=100)
    b = a.copy()
    b.iloc[:wrong] *= 3
    row = only(gl.compare(a, b))
    assert row.agree == pytest.approx(1 - wrong / 100) and row.verdict == verdict


@pytest.mark.parametrize(("flat", "verdict"), [(78, "b is 1 day late"), (82, "different")])
def test_moving_must_help_a_lot(flat, verdict):
    # On flat days both ways agree. 77 of 99 days agree unmoved, or 81 of 99: +22 or +18 points.
    a = pd.Series(100 * 1.05 ** np.maximum(np.arange(100) - flat + 1, 0), flow(days=100).index)
    row = only(gl.compare(a, moved(a, 1)))
    assert row.agree == pytest.approx((flat - 1) / 99, abs=0.001)
    assert row.agree_shifted == 1 and row.verdict == verdict


def test_a_flat_record_moved_by_a_day_is_still_the_same():
    flat = pd.Series(5.0, flow().index)
    assert only(gl.compare(flat, moved(flat, 1))).verdict == "same"


# Which days count


def test_days_with_almost_no_water_are_left_out():
    a, b = flow(), flow() * 1.5
    a.iloc[:200], b.iloc[:200] = 0.0, 0.049
    row = only(gl.compare(a, b))
    assert (row.days, row.agree) == (165, 0)


def test_a_day_counts_when_only_one_record_is_dry():
    a, b = flow(days=100), flow(days=100)
    b.iloc[:30] = 0.0
    row = only(gl.compare(a, b))
    assert (row.days, row.agree) == (100, 0.7)


def test_a_dry_year_says_nothing():
    dry = pd.Series(0.0, flow().index)
    row = only(gl.compare(dry, dry))
    assert (row.days, row.verdict) == (0, "too few days") and np.isnan(row.agree)


def test_days_missing_in_one_record_are_left_out():
    a, b = flow(), flow().drop(flow().index[50:60])
    a.iloc[:10] = np.nan
    a.iloc[10] = np.inf
    assert only(gl.compare(a, b)).days == 365 - 11 - 10


def test_water_that_flows_backwards_is_compared_by_size():
    row = only(gl.compare(-flow(), -flow()))
    assert (row.days, row.verdict) == (365, "same")


def test_no_days_in_common_gives_an_empty_table():
    result = gl.compare(flow("2018-01-01"), flow("2020-01-01"))
    assert list(result.columns) == ["year", "days", "agree", "agree_shifted", "shift", "verdict"]
    assert len(result) == 0
    assert len(gl.compare(flow(), flow().iloc[:0])) == 0


@pytest.mark.parametrize(("tolerance", "agree"), [(0.02, 0), (0.05, 1)])
def test_you_can_set_how_close_two_values_must_be(tolerance, agree):
    assert only(gl.compare(flow(), flow() * 1.03, tolerance=tolerance)).agree == agree


# What the records may look like


def as_table(record, when="time", value="value"):
    return pd.DataFrame({when: record.index, value: record.to_numpy()})


@pytest.mark.parametrize(
    "change",
    [
        lambda t: t,
        lambda t: t.rename(columns={"time": "Date", "value": "VALUE"}),
        lambda t: t.assign(time=t.time.dt.strftime("%Y-%m-%d")),
        lambda t: t.assign(time=t.time.dt.strftime("%Y-%m-%dT00:00:00-06:00")),
        lambda t: t.assign(time=t.time.dt.tz_localize("America/Regina")),
        lambda t: t.assign(time=t.time + pd.Timedelta(hours=12)),
        lambda t: t.assign(time=[date(d.year, d.month, d.day) for d in t.time]),
        lambda t: t.assign(value=t.value.astype(str)),
        lambda t: t.assign(value=t.value.astype("Float64")),
        lambda t: t.iloc[::-1],
    ],
    ids=["plain", "names", "text", "text with zone", "zone", "noon", "date", "text values", "nullable", "backwards"],
)
def test_a_table_can_come_in_many_forms(change):
    row = only(gl.compare(flow(), change(as_table(flow()))))
    assert (row.days, row.verdict) == (365, "same")


def test_polars_tables_and_saved_files_work(tmp_path):
    polars = pytest.importorskip("polars")
    as_table(flow()).to_csv(tmp_path / "flow.csv", index=False)
    record = polars.read_csv(tmp_path / "flow.csv", try_parse_dates=True)
    assert only(gl.compare(tmp_path / "flow.csv", record)).verdict == "same"


def test_a_series_with_a_time_zone_keeps_its_own_dates():
    record = flow()
    record.index = record.index.tz_localize("Pacific/Auckland")
    assert only(gl.compare(flow(), record)).verdict == "same"


# What can go wrong


def test_two_values_on_one_day_are_explained():
    twice = pd.concat([flow(), flow().iloc[[4]]])
    with pytest.raises(ValueError, match="b has more than one value on 2019-01-05"):
        gl.compare(flow(), twice)


def test_a_table_without_the_right_columns_is_explained():
    with pytest.raises(ValueError, match="'flow'") as error:
        gl.compare(as_table(flow(), value="flow"), flow())
    assert "value" in str(error.value)
    with pytest.raises(ValueError, match="time"):
        gl.compare(flow(), as_table(flow(), when="day"))


def test_dates_that_can_be_read_two_ways_are_refused():
    record = flow().set_axis(flow().index.strftime("%d/%m/%Y"))
    with pytest.raises(ValueError, match="01/01/2019") as error:
        gl.compare(record, flow())
    assert "2016-01-31" in str(error.value)


def test_a_series_without_dates_is_explained():
    with pytest.raises(ValueError, match="date"):
        gl.compare(flow().reset_index(drop=True), flow())


def test_values_that_are_no_numbers_are_explained():
    table = as_table(flow()).astype({"value": object})
    table.loc[3, "value"] = "Ice"
    with pytest.raises(ValueError, match="'Ice'"):
        gl.compare(flow(), table)


def test_a_tolerance_in_percent_is_explained():
    with pytest.raises(ValueError, match="0.02"):
        gl.compare(flow(), flow(), tolerance=2)


def test_your_records_are_not_changed():
    a, b = flow(), as_table(flow())
    before = a.copy(), b.copy()
    gl.compare(a, b)
    pd.testing.assert_series_equal(a, before[0])
    pd.testing.assert_frame_equal(b, before[1])


def test_citation_names_the_river_maps_and_the_library(capsys):
    assert gl.citation() is None
    text = capsys.readouterr().out
    assert "HydroRIVERS" in text and "gaugelink" in text
