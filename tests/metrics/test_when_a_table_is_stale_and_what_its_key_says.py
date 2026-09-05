"""The freshness line, and what `primary_key_valid` puts in its report.

Two things in `table_checks.py` survived mutation, and both are about the
moment nothing is wrong.

`freshness_check` passes when `age <= max_age_seconds`. The suite tests
obviously fresh and obviously stale data, so the comparison could be narrowed
to `<` and nothing failed -- yet a freshness gate is set at a round number
*because* the data is expected to arrive close to it. A feed with
`max_age_seconds: 3600` on an hourly schedule spends its life within seconds
of that line, and which side "exactly an hour" falls on is the difference
between a quiet morning and a page.

The metric's own docstring calls it "deliberately not reproducible": the age
is measured against `datetime.now(timezone.utc)` at call time, so the same
data gives a different answer tomorrow. That is why no test could reach the
boundary before -- the clock moves between building the fixture and reading
it, so a timestamp built to be exactly at the limit is always a few
microseconds past it. The clock is frozen here instead, which is the only way
to put a reading *on* the line rather than near it.

`primary_key_valid` returns a count of invalid rows and puts `null_count` and
`duplicate_count` in `details` only when there are some. Both guards could be
widened to include zeros, which nothing asserted. A details block is what a
report renders as the findings, and "null_count: 0" listed among the findings
is a problem reported that does not exist -- read by a person as something to
investigate, and by anything summing the keys as a finding.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import polars as pl
import pytest

from heldtospec.metrics import table_checks
from heldtospec.metrics.table_checks import PrimaryKeyValid, freshness_check

#: An arbitrary instant. Nothing depends on which one, only that it holds
#: still while the metric reads it.
NOW = datetime(2026, 3, 2, 12, 0, tzinfo=timezone.utc)

MAX_AGE = 3600.0


class _FrozenMeta(type):
    """Keeps `isinstance(x, datetime)` working inside the metric.

    `freshness_check` uses the module-level `datetime` name twice: once to ask
    the time, and once to decide whether the column holds datetimes at all.
    Replacing the name with a stub that only answers `now()` would break the
    second use and send every column down the "not a datetime" branch, so the
    stub answers instance checks by deferring to the real class.
    """

    def __instancecheck__(cls, instance: object) -> bool:
        return isinstance(instance, datetime)


class _FrozenClock(metaclass=_FrozenMeta):
    @staticmethod
    def now(_tz: timezone | None = None) -> datetime:
        """The timezone argument is accepted and ignored: `NOW` is already
        UTC-aware, so there is nothing to convert."""
        return NOW


@pytest.fixture
def frozen_clock(monkeypatch):
    monkeypatch.setattr(table_checks, "datetime", _FrozenClock)


def _aged(seconds: float, *, aware: bool = True) -> pl.LazyFrame:
    stamp = NOW - timedelta(seconds=seconds)
    return pl.LazyFrame({"t": [stamp if aware else stamp.replace(tzinfo=None)]})


class TestTheFreshnessLine:
    """`max_age_seconds`, at exactly the age it names."""

    def test_the_clock_really_is_held_still(self, frozen_clock):
        """Guard: without this every row below is testing the wall clock."""
        result = freshness_check(
            _aged(1234.0), timestamp_col="t", max_age_seconds=MAX_AGE
        )

        assert result.details["age_seconds"] == 1234.0

    def test_data_exactly_at_the_limit_is_fresh(self, frozen_clock):
        result = freshness_check(
            _aged(MAX_AGE), timestamp_col="t", max_age_seconds=MAX_AGE
        )

        assert result.value == 100.0
        assert result.error is None

    def test_a_second_past_it_is_stale(self, frozen_clock):
        result = freshness_check(
            _aged(MAX_AGE + 1), timestamp_col="t", max_age_seconds=MAX_AGE
        )

        assert result.value == 0.0
        assert "stale" in result.error

    def test_a_second_short_of_it_is_fresh(self, frozen_clock):
        result = freshness_check(
            _aged(MAX_AGE - 1), timestamp_col="t", max_age_seconds=MAX_AGE
        )

        assert result.value == 100.0

    def test_a_stale_result_names_both_numbers(self, frozen_clock):
        """The age and the bound, so the reader can see how far past it is."""
        result = freshness_check(
            _aged(7200.0), timestamp_col="t", max_age_seconds=MAX_AGE
        )

        assert "7200.0" in result.error
        assert "3600.0" in result.error

    def test_a_naive_timestamp_is_read_as_utc(self, frozen_clock):
        """The docstring says so, and getting it wrong shifts every age by the
        reader's offset from UTC -- silently, and by a whole number of hours."""
        result = freshness_check(
            _aged(30.0, aware=False), timestamp_col="t", max_age_seconds=MAX_AGE
        )

        assert result.details["age_seconds"] == 30.0

    def test_a_date_column_is_refused_with_a_reason(self, frozen_clock):
        """A date has no time of day, so its age is off by up to a day."""
        frame = pl.LazyFrame({"t": [NOW.date()]})

        result = freshness_check(frame, timestamp_col="t", max_age_seconds=MAX_AGE)

        assert result.value is None
        assert "is a date, not a datetime" in result.error

    def test_a_column_that_is_not_there_is_named(self):
        result = freshness_check(
            _aged(1.0), timestamp_col="absent", max_age_seconds=MAX_AGE
        )

        assert result.value is None
        assert "absent" in result.error

    def test_an_all_null_column_is_named(self):
        frame = pl.LazyFrame({"t": [None]}, schema={"t": pl.Datetime})

        result = freshness_check(frame, timestamp_col="t", max_age_seconds=MAX_AGE)

        assert result.value is None
        assert "empty or all null" in result.error


class TestWhatTheKeyCheckPutsInItsReport:
    """`details` carries the problems found, and only those."""

    @staticmethod
    def _key(rows: dict) -> object:
        return PrimaryKeyValid()(pl.LazyFrame(rows), key_columns=["id"])

    def test_a_sound_key_reports_nothing_at_all(self):
        result = self._key({"id": [1, 2, 3]})

        assert result.value == 0
        assert result.details == {}, (
            "a zero listed among the findings is a problem reported that does not exist"
        )

    def test_nulls_are_counted_and_named(self):
        result = self._key({"id": [1, None, 3]})

        assert result.value == 1
        assert result.details == {"null_count": 1}

    def test_duplicates_are_counted_and_named(self):
        result = self._key({"id": [1, 1, 3]})

        assert result.value == 1
        assert result.details == {"duplicate_count": 1}

    def test_neither_key_appears_when_only_the_other_applies(self):
        """Stated on its own because it is what the two guards are for: a
        table with duplicates and no nulls must not be reported as having
        zero nulls, and the reverse."""
        assert "duplicate_count" not in self._key({"id": [1, None, 3]}).details
        assert "null_count" not in self._key({"id": [1, 1, 3]}).details

    def test_both_are_reported_when_both_apply(self):
        result = self._key({"id": [1, 1, None]})

        assert result.value == 2
        assert result.details == {"null_count": 1, "duplicate_count": 1}

    def test_the_total_is_the_sum_of_what_it_reports(self):
        """The value and the details have to agree, or one of them is lying."""
        for rows in (
            {"id": [1, 2, 3]},
            {"id": [1, None, 3]},
            {"id": [1, 1, 3]},
            {"id": [1, 1, None]},
            {"id": [None, None, 1]},
        ):
            result = self._key(rows)
            assert result.value == sum(result.details.values()), (
                f"{rows} reported {result.value} against {result.details}"
            )
