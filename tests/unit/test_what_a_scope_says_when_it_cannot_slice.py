"""Three scope decisions that only show at their edges.

`scopes/` decides which rows and columns every metric sees, so a slice built
wrongly makes every number computed on it wrong. The package measured well --
`helpers.py` 25 of 25, `grouped` 6 of 6 -- and the seven survivors clustered
at edges rather than in the main paths, which is what a well-tested module's
gaps look like.

Five of them are real and are covered here.

**The advice for a sample larger than its data.** A fixed `n` on a table that
varies in size is an ordinary monitoring setup, and the day it holds fewer
rows than `n` the run dies with Polars' own message -- which names the one
option that changes the statistics and neither of the two that do not. The
guard deciding whether to add that advice is three clauses, and the boundary
matters: `n` equal to the row count is a sample that works, and advising on it
would train the reader to ignore the advice.

**A scope with no `column_range` at all.** The validation returns early when
there is nothing to validate, and both halves of that guard are needed:
tightening it either sends `None` to `str.split` or checks every named column
against an empty list and reports all of them missing.

**A single grouping key is a value, not a one-tuple.** The correlation scope
branches on how many `group_by` columns there are, and the branch decides
whether slice metadata carries `region="a"` or `region=("a",)`. Everything
downstream keys, groups and prints on that.

Fixture note, from four of my own tests this session that passed while holding
nothing: **the values are chosen so the correct and mutated answers differ in
shape, not merely in value.** Two group-by columns rather than one, so a
collapsed branch produces the wrong *type*; a row count that is neither zero
nor equal to the sample size where that would hide the boundary.

The other two survivors are equivalent mutants, both checked rather than
assumed:

`windowed.py:84` -- `min_ts is None or max_ts is None` narrowed to `and`. A
single `select(min, max)` over one column returns nulls together or not at
all: `min` is null exactly when every value is null, and so is `max`. The two
operands are the same predicate written twice, so no frame reaches the two
clauses disagreeing.

`slice.py:130` -- `len(filtered) < len(in_range)` widened to `<=`. The extra
case is equal lengths, and `resolve_columns` returns a subset in the original
order, so equal length means an identical list and the `select(filtered)` it
newly runs is a no-op. The mutant computes the same slices by a longer route.
"""

from __future__ import annotations

import polars as pl
import pytest

from heldtospec.config.models import AnalysisTask
from heldtospec.scopes.strategies.correlation import (
    PredictorTargetCorrelationScope,
    PredictorTargetCorrelationScopeOptions,
)
from heldtospec.scopes.strategies.sampled import SampledScope


class TestAdvisingOnASampleLargerThanItsData:
    """`n` above the row count, and the two values either side of it."""

    FRAME = pl.DataFrame({"a": [1, 2, 3]})

    @staticmethod
    def _advice(n, frame) -> str:
        from types import SimpleNamespace

        return SampledScope._sampling_advice(SimpleNamespace(n=n), frame)

    def test_a_sample_larger_than_the_table_is_advised(self):
        advice = self._advice(4, self.FRAME)

        assert "3 row(s)" in advice
        assert "asks for 4" in advice

    def test_a_sample_exactly_the_size_of_the_table_is_not(self):
        """Three rows and `n: 3` is a sample that works. Advising here trains
        the reader to ignore the advice that matters."""
        assert self._advice(3, self.FRAME) == ""

    def test_a_smaller_sample_is_not_either(self):
        assert self._advice(2, self.FRAME) == ""

    def test_no_sample_size_is_not_advised_about(self):
        """`fraction:` sampling has no `n`, and the guard's first clause is
        what stops it being described as one."""
        assert self._advice(None, self.FRAME) == ""

    def test_an_uncollected_frame_is_not_advised_about(self):
        """No row count means nothing to compare against; guessing would
        produce advice about a size nobody measured."""
        assert self._advice(5, None) == ""

    def test_the_advice_names_all_three_ways_out(self):
        """The reason it exists: Polars' own message names only
        `with_replacement`, which is the one option that changes the
        statistics."""
        advice = self._advice(4, self.FRAME)

        for option in ("fraction:", "`n`", "with_replacement: true"):
            assert option in advice


class TestASingleGroupingKeyIsAValue:
    """One `group_by` column yields a scalar; several yield a tuple."""

    FRAME = pl.LazyFrame(
        {
            "region": ["north", "north", "south"],
            "tier": ["gold", "silver", "gold"],
            "predictor": [1.0, 2.0, 3.0],
            "target": [2.0, 4.0, 6.0],
        }
    )

    def _slices(self, group_by: list[str]):
        scope = PredictorTargetCorrelationScope()
        task = AnalysisTask(
            name="correlate", dataset="sales", scope="predictor_target_correlation"
        )
        options = PredictorTargetCorrelationScopeOptions(
            predictor_cols=["predictor"], target_cols=["target"], group_by=group_by
        )
        return list(scope.generate_slices(self.FRAME, task, options))

    def test_one_key_puts_the_value_in_the_metadata(self):
        """`region="north"`, not `region=("north",)`. Everything downstream
        groups and prints on this field."""
        metadata = [meta for _slice, meta in self._slices(["region"])]

        assert {meta["region"] for meta in metadata} == {"north", "south"}

    def test_two_keys_put_both_values_in(self):
        """The branch's other side, and the reason this fixture uses two
        grouping columns rather than one: a collapsed branch produces a
        differently *shaped* value, which is visible, rather than a
        differently *ordered* one, which is not."""
        metadata = [meta for _slice, meta in self._slices(["region", "tier"])]

        assert {(m["region"], m["tier"]) for m in metadata} == {
            ("north", "gold"),
            ("north", "silver"),
            ("south", "gold"),
        }

    def test_the_two_shapes_produce_different_slice_counts(self):
        """Non-vacuity: two distinct regions against three distinct pairs, so
        a branch that treated one case as the other would also be visible in
        the count."""
        assert len(self._slices(["region"])) == 2
        assert len(self._slices(["region", "tier"])) == 3

    def test_no_grouping_yields_one_slice(self):
        assert len(self._slices([])) == 1


class TestAScopeWithNoColumnRange:
    """The validation returns early when there is nothing to validate."""

    @staticmethod
    def _validate(column_range, available):
        from types import SimpleNamespace

        from heldtospec.scopes.strategies.slice import SliceAggregateScope

        return SliceAggregateScope()._validate_range_columns(
            SimpleNamespace(column_range=column_range), available, "a_task"
        )

    def test_no_column_range_is_not_an_error(self):
        """Tightening the guard sends `None` to `str.split` -- an
        `AttributeError` out of a scope that was asked to do nothing."""
        assert self._validate(None, ["a", "b"]) is None

    def test_no_available_columns_is_not_an_error_either(self):
        """The other half. With no schema to check against, every named
        column would be reported missing from a range that may be perfectly
        correct."""
        assert self._validate("a,b", []) is None

    def test_a_range_naming_a_real_column_passes(self):
        assert self._validate("a,b", ["a", "b", "c"]) is None

    def test_a_range_naming_an_absent_column_is_refused(self):
        """Non-vacuity: the validation must still fire when both halves are
        present, or the early returns above are indistinguishable from a
        check that never runs."""
        from heldtospec.errors import ConfigError

        with pytest.raises(ConfigError):
            self._validate("a,zzz", ["a", "b", "c"])
