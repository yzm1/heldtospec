"""`type_mismatch_check` is the one validity percentage where 100.0 is bad.

Every neighbour in the package - `regex_match`, `email_format`, `uuid_format`,
`date_format_consistency` - reports the share of values that are *valid*, so a
rule reads `min: 95`. This one reports the share that is *suspicious*, so the
rule is `max:`. The value alone does not say which, so the direction is pinned
here rather than left to a docstring.

The defect that made it worse: a column with no non-null values reported

    all-null String  -> 0.0
    0-row String     -> 0.0

a percentage over an empty denominator, and on the wrong side of the rule -
"0% suspicious" passes any `max:`, so the gate could not fail on the one input
where nothing at all is known. Its direct sibling `regex_match` already
answered that same input with `value=None` and an error.

Boolean and Date columns returned a bare `None` with no reason and no warning,
which `scope: each_column` produces as a matter of course.
"""

import datetime as dt

import polars as pl
import pytest


def _check(frame):
    from heldtospec.metrics.validity.types import type_mismatch_check

    return type_mismatch_check(frame)


class TestTheMeasurementItself:
    def test_the_share_of_numeric_looking_strings(self):
        assert _check(pl.DataFrame({"v": ["1", "2", "a", "b"]}).lazy()).value == 50.0

    def test_nulls_leave_both_numerator_and_denominator(self):
        """1 numeric of 2 non-null, not of 3 rows."""
        result = _check(pl.DataFrame({"v": ["1", None, "a"]}).lazy())
        assert result.value == 50.0
        assert result.details["checked"] == 2
        assert result.details["nulls_excluded"] == 1

    def test_the_denominator_is_named_in_details(self):
        result = _check(pl.DataFrame({"v": ["1", "2", "a", "b"]}).lazy())
        assert result.details["numeric_looking"] == 2
        assert result.details["checked"] == 4


class TestTheDirectionIsInverted:
    def test_an_all_suspicious_column_scores_100_not_0(self):
        """The property: worse data scores higher."""
        clean = _check(pl.DataFrame({"v": ["a", "b", "c"]}).lazy()).value
        dirty = _check(pl.DataFrame({"v": ["1", "2", "3"]}).lazy()).value
        assert clean == 0.0
        assert dirty == 100.0
        assert dirty > clean, "higher must mean worse - the rule is `max:`"

    def test_the_docstring_says_max_not_min(self):
        from heldtospec.metrics.validity.types import type_mismatch_check

        assert "max:" in type_mismatch_check.__doc__


class TestAnEmptyDenominatorIsUndefinedNotZero:
    @pytest.mark.parametrize(
        "frame",
        [
            pl.DataFrame({"v": [None, None]}, schema={"v": pl.String}).lazy(),
            pl.DataFrame({"v": []}, schema={"v": pl.String}).lazy(),
        ],
        ids=["all-null", "zero-rows"],
    )
    def test_no_non_null_values_gives_none_and_an_error(self, frame):
        result = _check(frame)
        assert result.value is None, (
            f"returned {result.value} - a percentage over an empty denominator, "
            "and 0.0 passes every `max:` rule"
        )
        assert result.error is not None

    def test_the_sibling_regex_match_answers_the_same_input_the_same_way(self):
        """The convention this fix follows, not one invented for this metric."""
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_all_metrics

        discover_and_load_all_metrics()
        frame = pl.DataFrame({"v": [None, None]}, schema={"v": pl.String}).lazy()
        sibling = get_all_metrics()["regex_match"](frame, pattern="^[0-9]+$")
        assert sibling.value is None and sibling.error is not None
        mine = _check(frame)
        assert mine.value is None and mine.error is not None


class TestDtypesThatMustStayQuiet:
    """`scope: each_column` hands this metric every column of the dataset."""

    @pytest.mark.parametrize(
        "frame",
        [
            pl.DataFrame({"v": [True, False]}).lazy(),
            pl.DataFrame({"v": [dt.date(2024, 1, 1)]}).lazy(),
            pl.DataFrame({"v": [dt.datetime(2024, 1, 1)]}).lazy(),
        ],
        ids=["boolean", "date", "datetime"],
    )
    def test_an_inapplicable_dtype_neither_answers_nor_fails_the_run(self, frame):
        result = _check(frame)
        assert result.value is None
        assert result.error is None, "an inapplicable column must not fail the run"
        assert "reason" in result.details

    def test_a_numeric_column_still_reports_zero(self):
        """Unchanged, and true by construction - pinned so it is not lost."""
        result = _check(pl.DataFrame({"v": [1, 2, 3]}).lazy())
        assert result.value == 0.0
        assert result.details["dtype"] == "Int64"

    def test_an_empty_slice_says_so(self):
        result = _check(pl.DataFrame().lazy())
        assert result.value is None
        assert "No columns" in result.error


class TestWhatFloatAccepts:
    """Broad on purpose, and undocumented before - a threshold is set against
    these, so they are pinned rather than left to Python's `float()`."""

    @pytest.mark.parametrize(
        "value", ["inf", "-inf", "nan", "NaN", "Infinity", "1e5", "1_000", "+5", "-.5"]
    )
    def test_counted_as_numeric_looking(self, value):
        assert _check(pl.DataFrame({"v": [value]}).lazy()).value == 100.0

    @pytest.mark.parametrize("value", ["0x10", "1,000", "", " ", "abc"])
    def test_not_counted(self, value):
        assert _check(pl.DataFrame({"v": [value]}).lazy()).value == 0.0

    @pytest.mark.parametrize("value", ["٣", "１２"])
    def test_non_ascii_digits_count_which_a_polars_cast_would_not(self, value):
        """The reason the row-wise loop cannot be swapped for a Polars cast."""
        assert _check(pl.DataFrame({"v": [value]}).lazy()).value == 100.0
        cast_says = (
            pl.DataFrame({"v": [value]})
            .lazy()
            .select(pl.col("v").cast(pl.Float64, strict=False).is_not_null())
            .collect()
            .item()
        )
        assert cast_says is False, "if Polars starts accepting this, revisit the loop"
