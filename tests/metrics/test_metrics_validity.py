from datetime import date, datetime, timedelta, timezone

import polars as pl
import pytest

from heldtospec.metrics.validity_checks import (
    AllowedValues,
    ForbiddenValues,
    FutureDateCheck,
    LeadingTrailingWhitespace,
    StringLengthRange,
    ValueRange,
    monotonic_check,
)


def test_value_range():
    df = pl.LazyFrame({"a": [1, 5, 10, 15, 20]})
    metric = ValueRange()

    # Test min only
    result = metric(df, min_value=5)
    assert result.value == 1  # 1 is < 5

    # Test max only
    result = metric(df, max_value=15)
    assert result.value == 1  # 20 is > 15

    # Test range
    result = metric(df, min_value=5, max_value=15)
    assert result.value == 2  # 1 and 20 are out of range

    # ASSERTED THE DEFECT: "Test no range -> 0" pinned zero violations of a
    # constraint that was never stated, so a config naming the metric and
    # forgetting the bounds passed unconditionally under `max: 0`.
    result = metric(df)
    assert result.value is None
    assert "min_value or max_value" in result.error


def test_allowed_values():
    df = pl.LazyFrame({"a": ["A", "B", "C", "D"]})
    metric = AllowedValues()

    result = metric(df, values=["A", "B"])
    assert result.value == 2  # C and D are invalid


def test_forbidden_values():
    df = pl.LazyFrame({"a": ["A", "B", "C", "D"]})
    metric = ForbiddenValues()

    result = metric(df, values=["A", "B"])
    assert result.value == 2  # A and B are invalid


def test_string_length_range():
    df = pl.LazyFrame({"a": ["a", "bb", "ccc", "dddd", "eeeee"]})
    metric = StringLengthRange()

    # Test min
    result = metric(df, min_length=3)
    assert result.value == 2  # "a", "bb"

    # Test max
    result = metric(df, max_length=3)
    assert result.value == 2  # "dddd", "eeeee"

    # Test range
    result = metric(df, min_length=2, max_length=4)
    assert result.value == 2  # "a" (1), "eeeee" (5)


def test_leading_trailing_whitespace():
    df = pl.LazyFrame({"a": ["clean", " leading", "trailing ", " both ", "  double  "]})
    metric = LeadingTrailingWhitespace()

    result = metric(df)
    assert result.value == 4  # All except "clean"


def test_future_date_check():
    now = datetime.now()
    future = now + timedelta(days=1)
    past = now - timedelta(days=1)

    df = pl.LazyFrame({"d": [now, future, past]})
    metric = FutureDateCheck()

    # Test with default (now)
    # future is > now (invalid)
    # now is not > now (valid)
    # past is < now (valid)
    # So 1 invalid
    result = metric(df)
    assert result.value == 1

    # Test with explicit reference date
    # Set ref to future + 1 day
    ref = future + timedelta(days=1)
    result = metric(df, reference_date=ref)
    assert result.value == 0  # All are before ref

    # Set ref to past
    result = metric(df, reference_date=past)
    assert result.value == 2  # now and future are > past


def test_monotonic_check_increasing():
    df = pl.LazyFrame({"a": [1, 2, 3, 4, 5]})
    result = monotonic_check(df, direction="increasing", strict=True)
    assert result.value == 0

    df = pl.LazyFrame({"a": [1, 2, 2, 3]})
    result = monotonic_check(df, direction="increasing", strict=True)
    assert result.value == 1  # 2->2 is not strictly increasing

    result = monotonic_check(df, direction="increasing", strict=False)
    assert result.value == 0  # 2->2 is non-decreasing

    df = pl.LazyFrame({"a": [1, 3, 2, 4]})
    result = monotonic_check(df, direction="increasing", strict=True)
    assert result.value == 1  # 3->2 is decreasing


def test_monotonic_check_decreasing():
    df = pl.LazyFrame({"a": [5, 4, 3, 2, 1]})
    result = monotonic_check(df, direction="decreasing", strict=True)
    assert result.value == 0

    df = pl.LazyFrame({"a": [5, 4, 4, 3]})
    result = monotonic_check(df, direction="decreasing", strict=True)
    assert result.value == 1  # 4->4 is not strictly decreasing

    result = monotonic_check(df, direction="decreasing", strict=False)
    assert result.value == 0  # 4->4 is non-increasing


from heldtospec.metrics.validity_checks import date_format_consistency


def test_date_format_consistency_valid():
    df = pl.LazyFrame({"date": ["2023-01-01", "2023-01-02"]})
    result = date_format_consistency(df, format="%Y-%m-%d")
    assert result.value == 100.0


def test_date_format_consistency_invalid():
    df = pl.LazyFrame({"date": ["2023-01-01", "01/02/2023"]})
    # 1 valid, 1 invalid
    result = date_format_consistency(df, format="%Y-%m-%d")
    assert result.value == 50.0


def test_date_format_consistency_mixed_nulls():
    df = pl.LazyFrame({"date": ["2023-01-01", None, "invalid"]})
    # Total non-null: 2. Valid: 1.
    result = date_format_consistency(df, format="%Y-%m-%d")
    assert result.value == 50.0


def test_date_format_consistency_datetime():
    df = pl.LazyFrame({"ts": ["2023-01-01 10:00:00", "2023-01-01 11:00:00"]})
    result = date_format_consistency(df, format="%Y-%m-%d %H:%M:%S")
    assert result.value == 100.0


def test_date_format_consistency_wrong_type():
    df = pl.LazyFrame({"num": [1, 2]})
    result = date_format_consistency(df, format="%Y-%m-%d")
    assert result.value is None


class TestThePatternMetricsAgreeAboutNothingToCheck:
    """They answered in OPPOSITE directions. On the same all-null column
    `regex_match` returned **0.0** - the worst possible score, "no value
    matched" - while `date_format_consistency` returned **100.0**, the best.
    `min: 100` failed one and passed the other for the same situation, and
    neither number is a statement about data that is not there.

    `regex_match` with no columns at all did not return anything: it indexed
    `names()[0]` and raised IndexError.
    """

    def _regex(self, frame):
        from heldtospec.metrics.validity.patterns import regex_match

        return regex_match(frame, pattern="^a$")

    def _dates(self, frame):
        from heldtospec.metrics.validity.patterns import date_format_consistency

        return date_format_consistency(frame, format="%Y-%m-%d")

    FRAMES = {
        "no columns": pl.LazyFrame(),
        "all-null column": pl.LazyFrame({"v": [None, None]}, schema={"v": pl.String}),
        "empty column": pl.LazyFrame({"v": []}, schema={"v": pl.String}),
    }

    @pytest.mark.parametrize("name", sorted(FRAMES))
    def test_regex_match_returns_none(self, name):
        result = self._regex(self.FRAMES[name])
        assert result.value is None
        assert result.error

    @pytest.mark.parametrize("name", sorted(FRAMES))
    def test_date_format_consistency_returns_none(self, name):
        result = self._dates(self.FRAMES[name])
        assert result.value is None
        assert result.error

    @pytest.mark.parametrize("name", sorted(FRAMES))
    def test_the_two_agree(self, name):
        """The property: siblings must not disagree about the same input."""
        assert (
            self._regex(self.FRAMES[name]).value == self._dates(self.FRAMES[name]).value
        )

    def test_no_columns_does_not_raise(self):
        """It raised IndexError from `names()[0]` - a crash, not a result."""
        assert self._regex(pl.LazyFrame()).value is None

    def test_real_data_is_unaffected(self):
        """The cases that must not move."""
        from heldtospec.metrics.validity.patterns import (
            date_format_consistency,
            regex_match,
        )

        assert (
            regex_match(
                pl.LazyFrame({"v": ["a1", "a2", "a3", "b"]}), pattern="^a"
            ).value
            == 75.0
        )
        assert date_format_consistency(
            pl.LazyFrame({"v": ["2024-01-01", "2024-02-01", "nope"]}),
            format="%Y-%m-%d",
        ).value == pytest.approx(66.667, abs=1e-2)


class TestRegexMatchSemanticsAreStated:
    def _match(self, values, pattern, **kwargs):
        from heldtospec.metrics.validity.patterns import regex_match

        return regex_match(pl.LazyFrame({"v": values}), pattern=pattern, **kwargs)

    def test_it_searches_rather_than_fullmatching(self):
        """`[0-9]{3}` matches inside "abc1234567"; anchoring is the user's job."""
        assert self._match(["abc1234567"], "[0-9]{3}").value == 100.0
        assert self._match(["abc1234567"], "^[0-9]{3}$").value == 0.0

    def test_nulls_are_skipped_not_counted_as_failures(self):
        result = self._match(["a", None, "a", None], "^a$")
        assert result.value == 100.0
        assert result.details["checked"] == 2

    def test_a_non_string_column_is_matched_against_its_text_form(self):
        """Kept, because matching the text of a date or number is a real use -
        but `details['dtype']` now says what was matched against."""
        result = self._match([1, 2, 3], "^[0-9]+$")
        assert result.value == 100.0
        assert result.details["dtype"] == "Int64"

    def test_case_insensitivity_is_a_parameter(self):
        assert self._match(["ABC"], "^abc$").value == 0.0
        assert self._match(["ABC"], "^abc$", case_sensitive=False).value == 100.0

    def test_python_regex_features_polars_rejects_still_work(self):
        """The reason the Python loop is kept. Polars' Rust regex rejects
        lookahead and backreferences with a parse error; both work here, so a
        rewrite to `str.contains` would break patterns that work today."""
        assert self._match(["foo123", "foobar"], r"^(?=.*[0-9]).+$").value == 50.0
        assert self._match(["abcabc", "abcdef"], r"(abc)\1").value == 50.0

    def test_polars_really_does_reject_them(self):
        """Guards the claim above: if Polars ever accepts these, the Python
        loop is no longer load-bearing and can be revisited."""
        frame = pl.DataFrame({"v": ["foo123"]})
        for pattern in (r"^(?=.*[0-9]).+$", r"(abc)\1"):
            with pytest.raises(Exception):
                frame.select(pl.col("v").str.contains(pattern)).item()


SHARED_NUMBERS = [1, 5, 10, 50, 100]  # three of five lie inside [1, 10]


class TestTheRangeMetricsDisagreeAndSaySo:
    """IC-65, the audit's longest-running cross-reference. `range_check` and
    `value_range` live in the same file, answer the same question, take
    different parameter names and point in opposite directions::

        five numbers, three inside [1, 10]
          range_check(min=1, max=10)              ->  60.0   % INSIDE   min:
          value_range(min_value=1, max_value=10)  ->     2   rows OUT   max:

    Reaching for one by analogy with the other gives a threshold pointing the
    wrong way, and nothing says so. I got the direction wrong twice while
    auditing, which is the reader's experience too.

    No value is changed here - flipping one would move every threshold already
    written against it. These tests pin the directions so a future change
    cannot do it silently.
    """

    FRAME = pl.LazyFrame({"v": SHARED_NUMBERS})

    def test_range_check_is_a_percentage_inside(self):
        from heldtospec.metrics.validity.ranges import range_check

        assert range_check(self.FRAME, min=1, max=10).value == 60.0

    def test_value_range_is_a_count_outside(self):
        from heldtospec.metrics.validity.ranges import ValueRange

        assert ValueRange()(self.FRAME, min_value=1, max_value=10).value == 2

    def test_they_move_in_opposite_directions_as_the_data_degrades(self):
        """The property: widening the violation makes one fall and the other
        rise. If a future change flips either, this fails."""
        from heldtospec.metrics.validity.ranges import ValueRange, range_check

        worse = pl.LazyFrame({"v": [1, 500, 600, 700, 800]})
        assert (
            range_check(worse, min=1, max=10).value
            < range_check(self.FRAME, min=1, max=10).value
        )
        assert (
            ValueRange()(worse, min_value=1, max_value=10).value
            > ValueRange()(self.FRAME, min_value=1, max_value=10).value
        )

    def test_perfect_data_sits_at_the_good_end_of_each_scale(self):
        from heldtospec.metrics.validity.ranges import ValueRange, range_check

        clean = pl.LazyFrame({"v": [1, 2, 3]})
        assert range_check(clean, min=1, max=10).value == 100.0
        assert ValueRange()(clean, min_value=1, max_value=10).value == 0

    def test_the_parameter_names_really_do_differ(self):
        """Guards the docstring's claim, which is the whole point of the
        cross-reference."""
        import inspect

        from heldtospec.metrics.validity.ranges import ValueRange, range_check

        assert set(inspect.signature(range_check).parameters) >= {"min", "max"}
        assert set(inspect.signature(ValueRange().__call__).parameters) >= {
            "min_value",
            "max_value",
        }

    @pytest.mark.parametrize(
        "obj_name",
        ["range_check", "ValueRange", "numeric_precision", "monotonic_check"],
    )
    def test_every_docstring_carries_the_table(self, obj_name):
        import inspect

        import heldtospec.metrics.validity.ranges as ranges

        doc = inspect.getdoc(getattr(ranges, obj_name))
        assert "range_check" in doc and "value_range" in doc, obj_name
        assert "``min:``" in doc or "``max: 0``" in doc, obj_name


class TestValueRangeNeedsABound:
    def test_neither_bound_is_an_error(self):
        """It returned 0 - zero violations of a constraint never stated."""
        from heldtospec.metrics.validity.ranges import ValueRange

        result = ValueRange()(pl.LazyFrame({"v": SHARED_NUMBERS}))
        assert result.value is None
        assert "min_value or max_value" in result.error

    @pytest.mark.parametrize(
        ("kwargs", "expected"),
        # [1, 5, 10, 50, 100]: one below 5; two above 15; three outside [5, 15].
        [
            ({"min_value": 5}, 1),
            ({"max_value": 15}, 2),
            ({"min_value": 5, "max_value": 15}, 3),
        ],
    )
    def test_one_bound_is_enough(self, kwargs, expected):
        """The cases that must not move."""
        from heldtospec.metrics.validity.ranges import ValueRange

        assert (
            ValueRange()(pl.LazyFrame({"v": SHARED_NUMBERS}), **kwargs).value
            == expected
        )


class TestAPercentageOverAnEmptyDenominatorIsUndefined:
    """The rule this file settles: a **percentage** with nothing in the
    denominator is undefined and must be `None`, while a **count** over an
    empty set is honestly 0. `range_check` and `numeric_precision` returned
    100.0 - "every value is in range" about a column with no values, passing a
    `min: 100` gate on nothing - while `value_range` and `monotonic_check`
    returned 0, which is true.
    """

    ALL_NULL = pl.LazyFrame({"v": [None, None]}, schema={"v": pl.Int64})
    NO_COLUMNS = pl.LazyFrame()

    def test_range_check_is_undefined_on_an_all_null_column(self):
        from heldtospec.metrics.validity.ranges import range_check

        result = range_check(self.ALL_NULL, min=1, max=10)
        assert result.value is None
        assert result.error

    def test_numeric_precision_is_undefined_on_an_all_null_column(self):
        from heldtospec.metrics.validity.ranges import numeric_precision

        result = numeric_precision(self.ALL_NULL)
        assert result.value is None
        assert result.error

    def test_the_count_metrics_honestly_report_zero(self):
        """Not changed: no rows are outside an empty set, and none violate an
        order that has no pairs."""
        from heldtospec.metrics.validity.ranges import ValueRange, monotonic_check

        assert ValueRange()(self.ALL_NULL, min_value=1, max_value=10).value == 0
        assert monotonic_check(self.ALL_NULL).value == 0

    @pytest.mark.parametrize(
        "name", ["range_check", "value_range", "numeric_precision", "monotonic_check"]
    )
    def test_no_columns_is_an_error_everywhere(self, name):
        from heldtospec.metrics.validity.ranges import (
            ValueRange,
            monotonic_check,
            numeric_precision,
            range_check,
        )

        result = {
            "range_check": lambda: range_check(self.NO_COLUMNS, min=1, max=10),
            "value_range": lambda: ValueRange()(self.NO_COLUMNS, min_value=1),
            "numeric_precision": lambda: numeric_precision(self.NO_COLUMNS),
            "monotonic_check": lambda: monotonic_check(self.NO_COLUMNS),
        }[name]()
        assert result.value is None
        assert result.error


class TestMonotonicCheckSemantics:
    def _violations(self, values, **kwargs):
        from heldtospec.metrics.validity.ranges import monotonic_check

        return monotonic_check(pl.LazyFrame({"v": values}), **kwargs).value

    def test_the_first_row_is_always_valid(self):
        assert self._violations([5]) == 0

    @pytest.mark.parametrize(
        ("values", "kwargs", "expected"),
        [
            ([1, 2, 3], {}, 0),
            ([3, 2, 1], {}, 2),
            ([1, 1, 2], {}, 1),
            ([1, 1, 2], {"strict": False}, 0),
            ([3, 2, 1], {"direction": "decreasing"}, 0),
        ],
    )
    def test_the_documented_cases(self, values, kwargs, expected):
        assert self._violations(values, **kwargs) == expected

    def test_a_bad_direction_is_an_error_not_a_default(self):
        from heldtospec.metrics.validity.ranges import monotonic_check

        result = monotonic_check(pl.LazyFrame({"v": [1, 2]}), direction="Increasing")
        assert result.value is None
        assert "Invalid direction" in result.error


class TestNumericPrecisionIsNotFooledByFloats:
    """A hypothesis measurement killed: `col == col.round(d)` looked like it
    would misjudge values whose binary representation is inexact. It does not -
    twelve awkward two-decimal values including 1e10 + 0.25 all score 100.0,
    and genuine three-decimal values are correctly flagged."""

    def _precision(self, values, decimals=2):
        from heldtospec.metrics.validity.ranges import numeric_precision

        return numeric_precision(pl.LazyFrame({"v": values}), decimals=decimals).value

    def test_awkward_two_decimal_values_all_pass(self):
        values = [
            1.1,
            2.2,
            3.3,
            8.7,
            0.07,
            12.34,
            99.99,
            1e10 + 0.25,
            0.29,
            1.15,
            2.30,
            100.10,
        ]
        assert self._precision(values) == 100.0

    def test_three_decimal_values_are_flagged(self):
        assert self._precision([1.005, 2.675, 0.123]) == 0.0

    def test_a_mixture_is_counted(self):
        assert self._precision([1.10, 1.005, 2.20, 3.333]) == 50.0

    def test_integers_always_pass(self):
        assert self._precision([1, 2, 3]) == 100.0


class TestEnumCheckMembershipIsByValueThenText:
    """Membership was `str(v) in {str(a) for a in allowed}` - forgiving in one
    direction and wrong in the other::

        column [1, 2, 3]    allowed ['1', '2']  ->  66.67  (int matched str)
        column [1.0, 2.0]   allowed [1, 2]      ->   0.0   (str(1.0) != '1')

    The second is simply wrong: both values are in the allowed set and the
    metric reported that none were.
    """

    def _enum(self, values, allowed):
        from heldtospec.metrics.validity.sets import enum_check

        return enum_check(pl.LazyFrame({"v": values}), allowed=allowed)

    def test_floats_match_integer_allowed_values(self):
        assert self._enum([1.0, 2.0], [1, 2]).value == 100.0

    def test_integers_match_integer_allowed_values(self):
        assert self._enum([1, 2, 3], [1, 2]).value == pytest.approx(66.667, abs=1e-2)

    def test_the_text_fallback_still_works(self):
        """The old behaviour that was right - an int column against string
        allowed values."""
        assert self._enum([1, 2, 3], ["1", "2"]).value == pytest.approx(
            66.667, abs=1e-2
        )

    def test_strings_are_unaffected(self):
        """The case that must not move."""
        assert self._enum(["A", "B", "C", "D", "A"], ["A", "B"]).value == 60.0

    def test_a_genuinely_absent_value_still_fails(self):
        """Membership must not become so forgiving that it stops catching
        anything."""
        assert self._enum(["A", "B"], ["X"]).value == 0.0

    def test_an_unhashable_allowed_entry_does_not_raise(self):
        """A config can put a list in there; the text fallback covers it."""
        assert self._enum(["[1, 2]"], [[1, 2]]).value == 100.0


class TestTheSetMetricsDisagreeAndSaySo:
    """`enum_check` and `allowed_values` are the same check from opposite ends
    with different parameter names - the `range_check`/`value_range` pair
    again, in a second file."""

    FRAME = pl.LazyFrame({"v": ["A", "B", "C", "D", "A"]})

    def test_enum_check_is_a_percentage_in_the_set(self):
        from heldtospec.metrics.validity.sets import enum_check

        assert enum_check(self.FRAME, allowed=["A", "B"]).value == 60.0

    def test_allowed_values_is_a_count_outside_it(self):
        from heldtospec.metrics.validity.sets import AllowedValues

        assert AllowedValues()(self.FRAME, values=["A", "B"]).value == 2

    def test_they_move_in_opposite_directions(self):
        """The property. If a future change flips either, this fails."""
        from heldtospec.metrics.validity.sets import AllowedValues, enum_check

        worse = pl.LazyFrame({"v": ["X", "Y", "Z", "W", "V"]})
        assert (
            enum_check(worse, allowed=["A", "B"]).value
            < enum_check(self.FRAME, allowed=["A", "B"]).value
        )
        assert (
            AllowedValues()(worse, values=["A", "B"]).value
            > AllowedValues()(self.FRAME, values=["A", "B"]).value
        )

    def test_the_parameter_names_really_do_differ(self):
        import inspect

        from heldtospec.metrics.validity.sets import AllowedValues, enum_check

        assert "allowed" in inspect.signature(enum_check).parameters
        assert "values" in inspect.signature(AllowedValues().__call__).parameters

    @pytest.mark.parametrize("name", ["allowed_values", "forbidden_values"])
    def test_the_class_metrics_now_declare_their_parameter(self, name):
        """Both registered `parameters: None` for a metric that requires one,
        so `heldtospec plugins list` showed no argument at all."""
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_metric_metadata

        discover_and_load_all_metrics()
        parameters = get_metric_metadata(name).parameters
        assert parameters is not None
        assert "values" in parameters

    def test_forbidden_values_is_the_mirror(self):
        from heldtospec.metrics.validity.sets import ForbiddenValues

        assert ForbiddenValues()(self.FRAME, values=["C", "D"]).value == 2


class TestTheSetMetricsFollowTheEmptyInputRule:
    ALL_NULL = pl.LazyFrame({"v": [None, None]}, schema={"v": pl.String})

    def test_the_percentage_is_undefined(self):
        from heldtospec.metrics.validity.sets import enum_check

        result = enum_check(self.ALL_NULL, allowed=["A"])
        assert result.value is None
        assert result.error

    def test_the_counts_honestly_report_zero(self):
        """Not changed: no rows are outside the set, and none are in it."""
        from heldtospec.metrics.validity.sets import AllowedValues, ForbiddenValues

        assert AllowedValues()(self.ALL_NULL, values=["A"]).value == 0
        assert ForbiddenValues()(self.ALL_NULL, values=["A"]).value == 0

    def test_no_columns_carries_an_error_everywhere(self):
        from heldtospec.metrics.validity.sets import (
            AllowedValues,
            ForbiddenValues,
            enum_check,
        )

        empty = pl.LazyFrame()
        for result in (
            enum_check(empty, allowed=["A"]),
            AllowedValues()(empty, values=["A"]),
            ForbiddenValues()(empty, values=["A"]),
        ):
            assert result.value is None
            assert result.error

    def test_an_empty_criterion_list_is_left_alone(self):
        """Unlike `value_range` with no bound at all (Finding 246), an empty
        list is an explicit statement and each answer to it is true."""
        from heldtospec.metrics.validity.sets import (
            AllowedValues,
            ForbiddenValues,
            enum_check,
        )

        frame = pl.LazyFrame({"v": ["A", "B"]})
        assert enum_check(frame, allowed=[]).value == 0.0
        assert AllowedValues()(frame, values=[]).value == 2
        assert ForbiddenValues()(frame, values=[]).value == 0


class TestTheStringMetricsDoNotAbortTheRun:
    """Both refused a non-string column with an `error`, and an error fails the
    run - so one numeric column under `scope: each_column`, which sends every
    column to every metric, aborted everything. Finding 226 settled the shape
    for `string_checks.py`: `value=None` with a warning and no error."""

    NUMERIC = pl.LazyFrame({"v": [1, 2, 3]})

    def _metrics(self):
        from heldtospec.metrics.validity.strings import (
            LeadingTrailingWhitespace,
            StringLengthRange,
        )

        return [
            (
                "string_length_range",
                lambda f: StringLengthRange()(f, min_length=1, max_length=5),
            ),
            ("leading_trailing_whitespace", lambda f: LeadingTrailingWhitespace()(f)),
        ]

    @pytest.mark.parametrize("index", [0, 1])
    def test_it_returns_none_without_an_error(self, index):
        name, call = self._metrics()[index]
        result = call(self.NUMERIC)
        assert result.value is None, name
        assert result.error is None, name

    @pytest.mark.parametrize("index", [0, 1])
    def test_the_reason_names_the_column_and_dtype(self, index):
        _, call = self._metrics()[index]
        details = call(self.NUMERIC).details
        assert "'v'" in details["reason"]
        assert "Int64" in details["reason"]

    @pytest.mark.parametrize("index", [0, 1])
    def test_a_string_column_is_unaffected(self, index):
        """The case that must not move."""
        _, call = self._metrics()[index]
        assert call(pl.LazyFrame({"v": ["abc"]})).value is not None


class TestStringLengthRangeNeedsABound:
    """With neither bound it returned 0 - "nothing is out of range" for a range
    that was never given - so a config naming the metric and forgetting the
    bounds passed unconditionally under `max: 0`. The same shape as
    `value_range` (Finding 246): both parameters optional, both absent, no
    criterion expressed."""

    FRAME = pl.LazyFrame({"v": ["a", "abc", "abcdefghij"]})

    def _lengths(self, **kwargs):
        from heldtospec.metrics.validity.strings import StringLengthRange

        return StringLengthRange()(self.FRAME, **kwargs)

    def test_neither_bound_is_an_error(self):
        result = self._lengths()
        assert result.value is None
        assert "min_length or max_length" in result.error

    @pytest.mark.parametrize(
        ("kwargs", "expected"),
        [
            # ["a", "abc", "abcdefghij"] -> lengths 1, 3, 10
            ({"min_length": 2}, 1),
            ({"max_length": 5}, 1),
            ({"min_length": 2, "max_length": 5}, 2),
        ],
    )
    def test_one_bound_is_enough(self, kwargs, expected):
        """The cases that must not move. `_lengths` returns a MetricResult,
        so compare `.value` - the fourth time in this audit I wrote an
        expectation against the wrong shape."""
        assert self._lengths(**kwargs).value == expected

    def test_lengths_are_characters_not_bytes(self):
        """Finding 196 settled this across the length metrics."""
        from heldtospec.metrics.validity.strings import StringLengthRange

        # "naïve" is 5 characters and 6 bytes.
        frame = pl.LazyFrame({"v": ["naïve"]})
        assert StringLengthRange()(frame, min_length=1, max_length=5).value == 0
        assert StringLengthRange()(frame, min_length=6).value == 1

    def test_the_parameters_are_registered(self):
        """Neither was declared, so `heldtospec plugins list` showed no arguments
        for a metric that has two."""
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_metric_metadata

        discover_and_load_all_metrics()
        parameters = get_metric_metadata("string_length_range").parameters
        assert parameters is not None
        assert {"min_length", "max_length"} <= set(parameters)


class TestLeadingTrailingWhitespaceSemantics:
    def _count(self, values):
        from heldtospec.metrics.validity.strings import LeadingTrailingWhitespace

        return LeadingTrailingWhitespace()(pl.LazyFrame({"v": values})).value

    @pytest.mark.parametrize(
        ("values", "expected"),
        [
            (["a", "b"], 0),
            ([" a", "b"], 1),
            (["a ", "b"], 1),
            ([" a ", "b"], 1),
            (["a b", "c"], 0),
            (["   ", "b"], 1),
            (["\ta", "b\n"], 2),
            (["", "b"], 0),
        ],
    )
    def test_the_documented_cases(self, values, expected):
        assert self._count(values) == expected

    def test_trailing_means_end_of_value_not_end_of_line(self):
        """`"a \\nb"` has a space before its newline and does not count."""
        assert self._count(["a \nb", "c"]) == 0
        assert self._count(["b\n", "c"]) == 1


class TestBothStringMetricsAreCountsSoZeroIsHonest:
    """Under the Finding 247 rule a count over an empty set is 0, not None -
    and both of these were already right, so nothing changed."""

    ALL_NULL = pl.LazyFrame({"v": [None, None]}, schema={"v": pl.String})

    def test_string_length_range_reports_zero(self):
        from heldtospec.metrics.validity.strings import StringLengthRange

        assert StringLengthRange()(self.ALL_NULL, min_length=1, max_length=5).value == 0

    def test_leading_trailing_whitespace_reports_zero(self):
        from heldtospec.metrics.validity.strings import LeadingTrailingWhitespace

        assert LeadingTrailingWhitespace()(self.ALL_NULL).value == 0

    def test_nulls_are_skipped_rather_than_counted(self):
        from heldtospec.metrics.validity.strings import LeadingTrailingWhitespace

        frame = pl.LazyFrame({"v": [" a", None, "b"]}, schema={"v": pl.String})
        assert LeadingTrailingWhitespace()(frame).value == 1

    def test_no_columns_is_an_error_in_both(self):
        from heldtospec.metrics.validity.strings import (
            LeadingTrailingWhitespace,
            StringLengthRange,
        )

        empty = pl.LazyFrame()
        for result in (
            StringLengthRange()(empty, min_length=1),
            LeadingTrailingWhitespace()(empty),
        ):
            assert result.value is None
            assert "nothing to check" in result.error


class TestFutureDateCheckHandlesTheColumnsItIsGiven:
    """Three ways it failed on ordinary input.

    A **timezone-aware** column could not be compared at all, because the
    default `datetime.now()` is naive::

        could not evaluate '>' comparison between series 't' of dtype:
        Datetime('us', 'UTC') and series 'literal' of dtype: Datetime('us')

    A **string** `reference_date` - which is what a YAML config produces, and
    which the signature accepts - was passed straight to Polars::

        cannot compare 'date/datetime/time' to a string value

    with a comment above it reading "If string provided, let Polars handle
    comparison or parse it?" It does not.

    And a **non-temporal** column either raised (String, failing the run) or
    returned **0** (Int64) - a plausible "no future dates" for a column holding
    no dates at all, which `scope: each_column` produces as a matter of course.
    """

    PAST = datetime(2020, 1, 1)
    FUTURE = datetime(2999, 1, 1)

    def _check(self, frame, **kwargs):
        from heldtospec.metrics.validity.temporal import FutureDateCheck

        return FutureDateCheck()(frame, **kwargs)

    def _naive(self):
        return pl.LazyFrame({"t": [self.PAST, self.FUTURE]})

    def _aware(self):
        return pl.LazyFrame(
            {
                "t": [
                    self.PAST.replace(tzinfo=timezone.utc),
                    self.FUTURE.replace(tzinfo=timezone.utc),
                ]
            }
        )

    def _dates(self):
        return pl.LazyFrame({"t": [date(2020, 1, 1), date(2999, 1, 1)]})

    def test_a_timezone_aware_column_works_with_the_default_reference(self):
        result = self._check(self._aware())
        assert result.value == 1
        assert result.error is None

    def test_a_naive_column_still_works(self):
        """The case that must not move."""
        assert self._check(self._naive()).value == 1

    def test_a_date_column_still_works(self):
        assert self._check(self._dates()).value == 1

    @pytest.mark.parametrize("frame_name", ["_naive", "_aware", "_dates"])
    def test_an_iso_string_reference_is_parsed(self, frame_name):
        frame = getattr(self, frame_name)()
        result = self._check(frame, reference_date="2500-01-01")
        assert result.value == 1
        assert result.error is None

    def test_a_python_datetime_reference_still_works(self):
        assert (
            self._check(self._naive(), reference_date=datetime(2500, 1, 1)).value == 1
        )

    def test_an_unparseable_reference_says_so(self):
        result = self._check(self._naive(), reference_date="not a date")
        assert result.value is None
        assert "Could not parse reference_date" in result.error

    @pytest.mark.parametrize("values", [["a", "b"], [1, 2], [1.5, 2.5], [True, False]])
    def test_a_non_temporal_column_is_none_without_an_error(self, values):
        """An error fails the run, and `scope: each_column` meets these
        routinely. Int64 previously answered 0, which is worse than refusing."""
        result = self._check(pl.LazyFrame({"t": values}))
        assert result.value is None
        assert result.error is None
        assert "'t'" in result.details["reason"]

    def test_nulls_are_skipped(self):
        frame = pl.LazyFrame(
            {"t": [self.PAST, None, self.FUTURE]}, schema={"t": pl.Datetime}
        )
        assert self._check(frame, reference_date="2500-01-01").value == 1

    def test_an_all_null_column_honestly_reports_zero(self):
        """A count over an empty set is 0 under the Finding 247 rule."""
        frame = pl.LazyFrame({"t": [None, None]}, schema={"t": pl.Datetime})
        assert self._check(frame, reference_date="2500-01-01").value == 0

    def test_no_columns_is_an_error(self):
        result = self._check(pl.LazyFrame())
        assert result.value is None
        assert "nothing to check" in result.error

    def test_the_reference_is_reported_so_the_run_is_explicable(self):
        """The default is wall-clock, so the answer changes tomorrow; the
        reference actually used is now in details."""
        result = self._check(self._naive(), reference_date="2500-01-01")
        assert "2500-01-01" in result.details["reference_date"]

    def test_the_parameter_is_registered(self):
        """It was the reproducibility knob and `heldtospec plugins list` showed no
        way to set it."""
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_metric_metadata

        discover_and_load_all_metrics()
        parameters = get_metric_metadata("future_date_check").parameters
        assert parameters is not None
        assert "reference_date" in parameters
