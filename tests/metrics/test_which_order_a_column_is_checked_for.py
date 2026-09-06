"""`monotonic_check`'s two parameters, and `value_range`'s two bounds.

Both metrics were correct and almost entirely unheld: every comparison in
`monotonic_check`'s direction/strictness dispatch survived mutation, as did
both of `value_range`'s bound guards. Nothing here fixes code. It pins
semantics that a future edit could invert without a single test noticing --
and inverting either is silent, because both metrics count violations and a
`max: 0` gate reads the same whether the count is right or the comparison is
backwards.

The fixture is the whole design of this file. `monotonic_check` takes
`direction` and `strict`, so there are four combinations, and a test can only
tell them apart on a frame where all four disagree:

    frame          inc/strict  inc/loose  dec/strict  dec/loose
    [1, 2, 2, 3]        1          0          3           2
    [2, 2, 2]           2          0          2           0
    [1, 2, 3]           0          0          2           2

`[1, 2, 2, 3]` gives four distinct answers -- one flat step and an overall
rise, so strictness and direction each move the count independently.
`[2, 2, 2]` separates strict from loose but not increasing from decreasing,
and `[1, 2, 3]` separates direction but not strictness. Either of the latter
two reads as a perfectly sensible monotonicity fixture and would leave half
the dispatch free, which is roughly how it got that way.
"""

from __future__ import annotations

import polars as pl
import pytest


@pytest.fixture(scope="module")
def metrics():
    from heldtospec.metric_loader import discover_and_load_all_metrics
    from heldtospec.registry import get_all_metadata

    discover_and_load_all_metrics()
    return get_all_metadata()


def _frame(values: list) -> pl.LazyFrame:
    return pl.LazyFrame({"c": values}, schema={"c": pl.Int64})


class TestWhichOrderIsBeingChecked:
    """One frame, four answers."""

    ONE_FLAT_STEP = [1, 2, 2, 3]

    @pytest.mark.parametrize(
        ("direction", "strict", "violations"),
        [
            ("increasing", True, 1),
            ("increasing", False, 0),
            ("decreasing", True, 3),
            ("decreasing", False, 2),
        ],
    )
    def test_each_combination_counts_its_own_violations(
        self, metrics, direction, strict, violations
    ):
        result = metrics["monotonic_check"].callable(
            _frame(self.ONE_FLAT_STEP), direction=direction, strict=strict
        )

        assert result.value == violations

    def test_the_four_combinations_do_not_agree_on_this_frame(self, metrics):
        """The property the parametrised cases rest on. If a future fixture
        change made two combinations agree, those cases would still pass
        while testing less -- this fails instead."""
        answers = {
            metrics["monotonic_check"]
            .callable(_frame(self.ONE_FLAT_STEP), direction=d, strict=s)
            .value
            for d in ("increasing", "decreasing")
            for s in (True, False)
        }

        assert len(answers) == 4

    def test_a_strictly_rising_column_satisfies_increasing(self, metrics):
        result = metrics["monotonic_check"].callable(_frame([1, 2, 3]))

        assert result.value == 0

    def test_a_repeated_value_breaks_strict_but_not_loose(self, metrics):
        """The whole of what `strict` means, on the smallest frame that
        shows it."""
        flat = _frame([2, 2, 2])

        assert metrics["monotonic_check"].callable(flat, strict=True).value == 2
        assert metrics["monotonic_check"].callable(flat, strict=False).value == 0

    def test_increasing_is_the_default_direction(self, metrics):
        """Non-vacuity for every call above that omits `direction`: the
        default is a real choice, not an absence."""
        falling = _frame([3, 2, 1])

        assert metrics["monotonic_check"].callable(falling).value == 2
        assert (
            metrics["monotonic_check"].callable(falling, direction="decreasing").value
            == 0
        )

    def test_strict_is_the_default(self, metrics):
        flat = _frame([2, 2, 2])

        assert metrics["monotonic_check"].callable(flat).value == 2

    def test_a_direction_it_does_not_know_is_refused(self, metrics):
        """Named rather than treated as one of the two it does know -- a
        typo in `direction:` would otherwise silently check the wrong
        order."""
        result = metrics["monotonic_check"].callable(_frame([1, 2]), direction="up")

        assert result.value is None
        assert "up" in result.error

    def test_a_single_row_has_no_pair_to_compare(self, metrics):
        """`diff()` is null for the first element and a null comparison
        drops the row, so one row is zero violations rather than an error."""
        assert metrics["monotonic_check"].callable(_frame([5])).value == 0


class TestWhatRangeCheckDeclinesToMeasure:
    """The dtype guard, which nothing reached.

    `if col_name not in schema or not schema[col_name].is_numeric()`. The
    left clause is dead -- `col_name` is `schema.names()[0]`, so it is always
    in the schema -- which leaves the numeric test carrying the whole guard.
    Collapse the disjunction and a text column reaches a numeric comparison.
    """

    @pytest.mark.parametrize(
        ("label", "frame"),
        [
            ("text", pl.LazyFrame({"c": ["a", "b"]})),
            ("boolean", pl.LazyFrame({"c": [True, False]})),
        ],
    )
    def test_a_non_numeric_column_is_skipped_not_failed(self, metrics, label, frame):
        """A soft `None`, not an error: at `scope: each_column` this metric
        meets text columns as a matter of course, and failing the run on one
        would make the scope unusable."""
        result = metrics["range_check"].callable(frame, min=0.0, max=10.0)

        assert result.value is None
        assert result.error is None

    def test_a_numeric_column_is_measured(self, metrics):
        """Non-vacuity: the guard declines some columns, not all of them."""
        result = metrics["range_check"].callable(_frame([1, 5, 20]), min=0.0, max=10.0)

        assert result.value == pytest.approx(200 / 3)

    def test_an_inverted_range_is_refused_rather_than_measured(self, metrics):
        """`min > max` describes no interval at all, so every value is
        outside it and the metric would report 0.0 -- a number that looks
        like an answer. It raises instead."""
        from heldtospec.errors import MetricError

        with pytest.raises((ValueError, MetricError)) as raised:
            metrics["range_check"].callable(_frame([1, 2, 3]), min=10.0, max=1.0)

        assert "10" in str(raised.value) and "1" in str(raised.value)


class TestWhichBoundAValueViolates:
    """`value_range` counts rows outside; each bound is optional."""

    def test_a_lower_bound_alone_counts_only_what_falls_below(self, metrics):
        result = metrics["value_range"].callable(_frame([1, 5, 10]), min_value=5)

        assert result.value == 1

    def test_an_upper_bound_alone_counts_only_what_rises_above(self, metrics):
        result = metrics["value_range"].callable(_frame([1, 5, 10]), max_value=5)

        assert result.value == 1

    def test_the_two_bounds_together_count_both_ends(self, metrics):
        """Non-vacuity for the pair: with both bounds the count is the union,
        so neither guard can be the one doing all the work."""
        result = metrics["value_range"].callable(
            _frame([1, 5, 10]), min_value=5, max_value=5
        )

        assert result.value == 2

    def test_a_value_equal_to_a_bound_is_inside_it(self, metrics):
        """Both bounds are inclusive. A boundary that excludes the value it
        names turns `min_value: 0` on a column of zeros into a full sweep of
        violations."""
        result = metrics["value_range"].callable(
            _frame([0, 0, 0]), min_value=0, max_value=0
        )

        assert result.value == 0

    def test_stating_neither_bound_is_refused(self, metrics):
        """Zero violations of a constraint that was never stated would pass
        a `max: 0` gate no matter what the data held."""
        result = metrics["value_range"].callable(_frame([1, 2, 3]))

        assert result.value is None
        assert result.error is not None
