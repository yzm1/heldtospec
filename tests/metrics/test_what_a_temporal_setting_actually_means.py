"""The temporal quantities a user configures, and what each one actually means.

Four settings in `metrics/temporal.py` describe a span of time: the hours that
count as business hours, the days that do, how long a gap has to be before it
is a gap, and how old data may get before it is stale. Each is a number or a
string in somebody's config, and each was free.

The existing suite establishes that these metrics *work* -- a gap is found, a
weekend is excluded, stale data errors. What it never asks is where each line
falls. `TestSubSecondFrequenciesParse` is the clearest case: it checks five
frequency strings against a single five-hour gap, so `5ms`, `250ns`, `30s` and
`1w` all report one gap and all pass, whatever they were parsed as. It proves
the strings no longer raise. It cannot see `5ms` being read as five
nanoseconds.

That is the same shape found in `metrics/stats.py` and `ratelimit/bucket.py`:
the control flow is held and the amounts are free. Here the amounts are units
of time, where being wrong by a factor of a million produces no error at all
-- just a gap detector that never fires, or one that fires on every row.

**How each unit is pinned.** One assertion per unit is not enough, because a
misreading in one direction stays invisible. Two rows spaced one unit apart
with a two-unit frequency must find *no* gap: reading the unit as something
smaller makes the spacing enormous and a gap appears. Three units apart with a
one-unit frequency must find *one*: reading it as something larger swallows
the gap. Both directions, for every unit the parser accepts, is what makes the
scale observable rather than merely non-erroring.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta, timezone

import polars as pl
import pytest

from heldtospec.metrics.temporal import (
    business_hours_check,
    data_age_hours,
    gap_detection,
)

#: A Monday, so the weekday arithmetic below starts from a known day.
MONDAY = datetime(2026, 3, 2)

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

#: Every unit `parse_duration_string` accepts, with the span it names.
UNITS = {
    "w": timedelta(weeks=1),
    "d": timedelta(days=1),
    "h": timedelta(hours=1),
    "m": timedelta(minutes=1),
    "s": timedelta(seconds=1),
    "ms": timedelta(milliseconds=1),
    "us": timedelta(microseconds=1),
}


def test_the_fixture_day_really_is_a_monday():
    """Guard: every weekday expectation below is counted from here."""
    assert MONDAY.strftime("%A") == "Monday"


class TestHowLongAGapHasToBe:
    """`frequency` and `tolerance`, in the units they claim."""

    @staticmethod
    def _gaps(spacing: timedelta, **kwargs) -> object:
        rows = kwargs.pop("rows", 2)
        frame = pl.LazyFrame({"t": [MONDAY + i * spacing for i in range(rows)]})
        return gap_detection(frame, **kwargs)

    @pytest.mark.parametrize("unit", sorted(UNITS))
    def test_one_unit_apart_is_inside_a_two_unit_window(self, unit: str):
        """Reading the unit as anything smaller makes this spacing look
        enormous, and a gap appears where there is none."""
        result = self._gaps(UNITS[unit], frequency=f"2{unit}")

        assert result.error is None
        assert result.value == 0, f"'2{unit}' did not cover a gap of one {unit}"

    @pytest.mark.parametrize("unit", sorted(UNITS))
    def test_three_units_apart_is_outside_a_one_unit_window(self, unit: str):
        """The other direction: reading the unit as anything larger swallows
        the gap entirely."""
        result = self._gaps(3 * UNITS[unit], frequency=f"1{unit}")

        assert result.error is None
        assert result.value == 1, f"'1{unit}' did not notice a gap of three"

    def test_nanoseconds_are_measured_against_a_span_polars_can_hold(self):
        """A polars Datetime is microsecond-precision by default, so a
        nanosecond spacing is not representable. The unit is pinned from the
        other side instead: one microsecond is a thousand nanoseconds, so a
        500ns window leaves it outside and a 2000ns window covers it.
        """
        one_microsecond = timedelta(microseconds=1)

        assert self._gaps(one_microsecond, frequency="500ns").value == 1
        assert self._gaps(one_microsecond, frequency="2000ns").value == 0

    def test_the_whole_number_is_read_not_just_its_first_digit(self):
        """`15m` is fifteen minutes. Taking one character where the code means
        "all but the last" turns it into one, and every reading beyond a
        minute apart becomes a gap."""
        assert self._gaps(timedelta(minutes=10), frequency="15m").value == 0
        assert self._gaps(timedelta(minutes=20), frequency="15m").value == 1

    def test_tolerance_widens_the_window_rather_than_narrowing_it(self):
        """It is added to the frequency. Subtracting it instead reports gaps
        on data that is arriving exactly as configured, which is the opposite
        of what the parameter is for."""
        two_hours = timedelta(hours=2)

        assert self._gaps(two_hours, frequency="1h").value == 1
        assert self._gaps(two_hours, frequency="1h", tolerance="1h").value == 0

    def test_tolerance_can_be_a_different_unit_from_the_frequency(self):
        """Both go through the same parser, and nothing requires them to
        agree."""
        result = self._gaps(timedelta(minutes=61), frequency="1h", tolerance="120s")

        assert result.value == 0

    def test_a_gap_exactly_the_length_of_the_window_is_not_a_gap(self):
        """The comparison is `diff > threshold`, so arriving exactly on
        schedule is on schedule."""
        assert self._gaps(timedelta(hours=1), frequency="1h").value == 0

    def test_a_datetime_column_is_accepted_as_well_as_a_date_one(self):
        """The type guard is a disjunction over two temporal types, and only
        one of them was ever passed. Rejecting Datetime would refuse the
        commoner of the two outright."""
        result = self._gaps(timedelta(hours=3), frequency="1h")

        assert result.error is None
        assert result.value == 1

    def test_a_date_column_is_too(self):
        frame = pl.LazyFrame(
            {"t": [MONDAY.date(), (MONDAY + timedelta(days=3)).date()]}
        )

        result = gap_detection(frame, frequency="1d")

        assert result.error is None
        assert result.value == 1

    def test_a_column_that_is_not_temporal_at_all_is_refused(self):
        result = gap_detection(pl.LazyFrame({"t": [1, 2, 3]}), frequency="1h")

        assert result.value is None
        assert "not a Datetime or Date" in result.error


class TestWhichHoursAndDaysCountAsBusiness:
    """`start_hour`, `end_hour` and `weekdays_only`, at their edges."""

    @staticmethod
    def _percent(moments: list, **kwargs) -> float:
        return business_hours_check(pl.LazyFrame({"t": moments}), **kwargs).value

    def test_the_opening_hour_is_inside(self):
        """The window is half-open -- `[start, end)` -- so 09:00 counts."""
        assert self._percent([MONDAY.replace(hour=9)]) == 100.0

    def test_the_closing_hour_is_outside(self):
        """And 17:00 does not: 9-to-5 ends at five, it does not include the
        hour beginning at five. Widening this comparison passes an entire
        extra hour of every day as business hours.
        """
        assert self._percent([MONDAY.replace(hour=17)]) == 0.0

    def test_the_hour_before_opening_is_outside(self):
        assert self._percent([MONDAY.replace(hour=8)]) == 0.0

    def test_the_last_hour_inside_the_window_is_inside(self):
        assert self._percent([MONDAY.replace(hour=16)]) == 100.0

    def test_custom_hours_move_both_edges(self):
        """Non-vacuity: the boundaries follow the parameters rather than
        being baked in at 9 and 17."""
        at_seven = [MONDAY.replace(hour=7)]

        assert self._percent(at_seven) == 0.0
        assert self._percent(at_seven, start_hour=7, end_hour=19) == 100.0

    @pytest.mark.parametrize("index", range(5), ids=DAY_NAMES[:5])
    def test_every_weekday_counts(self, index: int):
        """Friday is the one that matters here. The check is `weekday <= 5`
        with Monday as 1, so narrowing it drops Friday -- a fifth of every
        working week reported as out-of-hours, with nothing to say so.
        """
        day = MONDAY + timedelta(days=index)

        assert self._percent([day.replace(hour=12)]) == 100.0

    @pytest.mark.parametrize("index", [5, 6], ids=DAY_NAMES[5:])
    def test_the_weekend_does_not(self, index: int):
        day = MONDAY + timedelta(days=index)

        assert self._percent([day.replace(hour=12)]) == 0.0

    def test_a_weekend_counts_when_weekdays_are_not_required(self):
        saturday = MONDAY + timedelta(days=5)

        assert self._percent([saturday.replace(hour=12)], weekdays_only=False) == 100.0

    def test_a_time_column_is_judged_on_the_hour_alone(self):
        """A `Time` has no date, so `weekdays_only` cannot be applied to it
        and is ignored rather than refused. The code says so with an `elif`
        whose body is `pass`; this is the behaviour that branch documents.
        """
        result = business_hours_check(
            pl.LazyFrame({"t": [time(12, 0), time(20, 0)]}), weekdays_only=True
        )

        assert result.error is None
        assert result.value == 50.0

    def test_a_date_column_is_refused_because_it_has_no_time(self):
        frame = pl.LazyFrame({"t": [MONDAY.date()]})

        result = business_hours_check(frame)

        assert result.value is None
        assert "Date column" in result.error


class TestWhenDataIsTooOld:
    """`max_age_hours` at exactly its own value.

    The existing tests measure 96 hours against bounds of 1 and 200, which
    settles the direction and leaves the edge untouched. A freshness gate is
    configured at a round number precisely because data is expected to arrive
    near it -- `max_age_hours: 24` on a daily feed spends most of its life
    within minutes of the line.
    """

    REFERENCE = datetime(2026, 3, 2, 12, 0, tzinfo=timezone.utc)

    def _age(self, hours_old: float, **kwargs):
        stamp = self.REFERENCE - timedelta(hours=hours_old)
        return data_age_hours(
            pl.LazyFrame({"t": [stamp]}),
            reference_time=self.REFERENCE.isoformat(),
            **kwargs,
        )

    def test_data_exactly_at_the_limit_is_still_fresh(self):
        result = self._age(24.0, max_age_hours=24.0)

        assert result.error is None
        assert result.details["is_fresh"] is True
        assert result.value == 24.0

    def test_an_hour_past_it_is_not(self):
        result = self._age(25.0, max_age_hours=24.0)

        assert result.error is not None
        assert result.details["is_fresh"] is False

    def test_an_hour_short_of_it_is(self):
        result = self._age(23.0, max_age_hours=24.0)

        assert result.error is None
        assert result.details["is_fresh"] is True

    def test_the_reported_age_is_the_measured_one(self):
        """Non-vacuity: the boundary rows above are only about the boundary if
        the age itself is right."""
        assert self._age(6.5).value == 6.5

    def test_the_default_bound_applies_when_none_is_given(self):
        """`is_fresh` keeps its meaning without a configured bound, so
        anything reading that flag is unaffected by supplying one."""
        result = self._age(24.0)

        assert result.error is None, "no bound was configured, so nothing gates"
        assert result.details["is_fresh"] is True
        assert result.details["max_age_hours"] == 24
