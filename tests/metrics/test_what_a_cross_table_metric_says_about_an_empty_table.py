"""Empty tables, counts that must add up, and the join-key threshold.

`metrics/cross_table/` compares a child table against a parent, and every one
of its metrics divides by a row count somewhere. Mutation found the same three
shapes across all three modules.

**The guard before the division.** Each ratio reads `x / total if total > 0
else <fallback>`, and widening the comparison to `>= 0` turns an empty table
into a `ZeroDivisionError` out of the middle of a run. An empty table is not
an error: a freshly created partition, a filtered slice that matched nothing,
a lookup table not yet populated. The suite never handed one to these metrics,
so every guard was free.

**The counts in `details`.** `valid_count` is `total - orphans` and
`duplicate_count` is `total - unique`, and both could be written as sums with
nothing failing. They are what a report prints beside the ratio, and a
`valid_count` larger than `total_count` is the kind of number a reader stops
trusting the whole report over.

**`join_key_uniqueness`'s threshold**, which gates: a ratio exactly at the
threshold must pass, for the same reason `min:` does elsewhere.

**A named parent that is not among the references** gets its own class,
because that guard is a disjunction repeated across four metrics and only its
empty-dict half was covered. A typo in a parent table name is the commonest
way to reach it, and the dict is not empty then -- it simply lacks that key,
which is the case an `and` would sail straight past into a `KeyError`.

**Argued equivalent and left alive**, each checked rather than assumed:

* `if orphan_count > 0` and `if unused_count > 0`, guarding the collection of
  a sample. Widened, they collect a sample from a frame with nothing in it,
  and `unique().limit(10).collect().to_series().to_list()` on an empty frame
  is `[]` -- exactly the value the variable was initialised to.
* `child_total > 0` and `parent_total > 0` in `_get_cardinality`, guarding
  `unique_count == total`. Widened, the zero case evaluates `0 == 0`, which is
  the `True` the `else` supplied.
* `assert references is not None and parent is not None` in
  `join_key_uniqueness`. It narrows types for mypy; the function has already
  returned an error for exactly that condition thirty lines above, so the
  assert cannot fail whatever its operator.
"""

from __future__ import annotations

import polars as pl
import pytest

from heldtospec.metrics.cross_table.cardinality import (
    _infer_relationship_type,
    cardinality_match,
    cardinality_ratio,
    cardinality_violations,
    join_cardinality,
)
from heldtospec.metrics.cross_table.integrity import (
    lookup_coverage,
    orphan_count,
    referential_integrity,
    referential_integrity_legacy,
    referential_integrity_percentage,
)
from heldtospec.metrics.cross_table.keys import join_key_uniqueness

PARENT = pl.LazyFrame({"id": [1, 2, 3]})
EMPTY_CHILD = pl.LazyFrame({"cid": []}, schema={"cid": pl.Int64})
EMPTY_PARENT = pl.LazyFrame({"id": []}, schema={"id": pl.Int64})

#: One orphan (99) among four rows, so ratios are 0.75 exactly.
CHILD = pl.LazyFrame({"cid": [1, 1, 2, 99]})


class TestAnEmptyTableIsNotAnError:
    @pytest.mark.parametrize(
        "metric", [referential_integrity, orphan_count], ids=lambda m: m.__name__
    )
    def test_an_empty_child_still_answers(self, metric):
        result = metric(
            EMPTY_CHILD,
            column="cid",
            references={"p": PARENT},
            parent="p",
            parent_column="id",
        )

        assert result.error is None
        assert result.details["total_count"] == 0
        assert result.details["orphan_percentage"] == 0.0

    def test_an_empty_child_has_no_orphans_and_full_integrity(self):
        """Nothing to be wrong about is not the same as everything wrong."""
        result = referential_integrity(
            EMPTY_CHILD,
            column="cid",
            references={"p": PARENT},
            parent="p",
            parent_column="id",
        )

        assert result.value == 1.0

    def test_an_empty_parent_gives_no_coverage_rather_than_raising(self):
        result = lookup_coverage(
            CHILD,
            column="cid",
            references={"p": EMPTY_PARENT},
            parent="p",
            parent_column="id",
        )

        assert result.error is None
        assert result.value == 0.0
        assert result.details["total_parent_count"] == 0

    def test_the_percentage_variant_takes_a_literal_key_list(self):
        """`referential_integrity_percentage` is the odd one out: it takes the
        parent keys as a list rather than a `references:` table, and returns a
        percentage of rows rather than a ratio. Its own division is guarded
        the same way and was reached by none of the calls above, because the
        signature differs.
        """
        result = referential_integrity_percentage(
            EMPTY_CHILD, fk_column="cid", parent_values=[1, 2, 3]
        )

        assert result.error is None
        assert result.value == 0.0
        assert result.details["total_rows"] == 0

    def test_a_column_of_only_nulls_reaches_the_same_guard(self):
        """Nulls are dropped before the count, so an all-null column is empty
        by the time the division happens -- a likelier arrival than a table
        with no rows at all."""
        all_null = pl.LazyFrame({"cid": [None, None]}, schema={"cid": pl.Int64})

        result = referential_integrity_percentage(
            all_null, fk_column="cid", parent_values=[1, 2, 3]
        )

        assert result.error is None
        assert result.details["total_rows"] == 0

    def test_the_percentage_variant_is_a_percentage(self):
        """Non-vacuity, and the distinction its docstring warns about: one
        orphan in four rows is 25.0, not 0.25."""
        result = referential_integrity_percentage(
            CHILD, fk_column="cid", parent_values=[1, 2, 3]
        )

        assert result.value == 25.0

    def test_the_legacy_variant_counts_distinct_values_and_guards_its_own_division(
        self,
    ):
        """`referential_integrity_legacy` is the third signature in this
        module and the only metric that counts distinct FK *values* rather
        than rows. Its denominator is a Python `len`, so widening its guard
        gives a plain `ZeroDivisionError` rather than a polars one.
        """
        result = referential_integrity_legacy(
            EMPTY_CHILD, fk_column="cid", parent_values=[1, 2, 3]
        )

        assert result.error is None
        assert result.value == 0
        assert result.details["total_unique_fk_values"] == 0

    def test_and_an_all_null_column_reaches_it_too(self):
        all_null = pl.LazyFrame({"cid": [None, None]}, schema={"cid": pl.Int64})

        result = referential_integrity_legacy(
            all_null, fk_column="cid", parent_values=[1, 2, 3]
        )

        assert result.error is None
        assert result.details["total_unique_fk_values"] == 0

    def test_the_legacy_variant_really_does_count_values_not_rows(self):
        """Non-vacuity, and the distinction its docstring is about: two rows
        carrying the same orphan key are one orphan value."""
        child = pl.LazyFrame({"cid": [1, 1, 2, 99, 99]})

        result = referential_integrity_legacy(
            child, fk_column="cid", parent_values=[1, 2, 3]
        )

        assert result.value == 1, "two rows, one distinct orphan value"
        assert result.details["orphan_basis"] == "distinct_fk_values"

    def test_an_empty_parent_side_has_no_ratio_either(self):
        """The right-hand side has its own division, its own guard, and its
        own counts -- none of which the left-hand tests reach."""
        result = join_key_uniqueness(
            CHILD,
            columns=["cid"],
            side="right",
            references={"p": EMPTY_PARENT},
            parent="p",
            parent_columns=["id"],
        )

        assert result.error is None
        assert result.details["right_uniqueness"]["ratio"] is None

    def test_an_empty_side_has_no_uniqueness_ratio_at_all(self):
        """`0/0` has no answer, so the ratio is `None` and a threshold on it
        is reported as unevaluated rather than silently passed or failed."""
        result = join_key_uniqueness(
            EMPTY_CHILD, columns=["cid"], side="left", threshold=1.0
        )

        assert result.value is None
        assert result.details["left_uniqueness"]["ratio"] is None
        assert result.details["passed_threshold"] is None


class TestTheCountsAddUp:
    """`details` must not contradict itself."""

    def test_valid_and_orphaned_rows_are_the_whole_table(self):
        result = referential_integrity(
            CHILD,
            column="cid",
            references={"p": PARENT},
            parent="p",
            parent_column="id",
        )
        details = result.details

        assert (
            details["valid_count"] + details["orphan_count"] == (details["total_count"])
        )
        assert details["valid_count"] == 3

    def test_the_ratio_matches_the_counts(self):
        result = referential_integrity(
            CHILD,
            column="cid",
            references={"p": PARENT},
            parent="p",
            parent_column="id",
        )

        assert result.value == pytest.approx(
            result.details["valid_count"] / result.details["total_count"]
        )

    def test_unique_and_duplicate_keys_are_the_whole_side(self):
        result = join_key_uniqueness(CHILD, columns=["cid"], side="left")
        side = result.details["left_uniqueness"]

        assert side["unique_count"] + side["duplicate_count"] == side["total_count"]
        assert side["duplicate_count"] == 1

    def test_and_the_same_holds_for_the_parent_side(self):
        """Written out separately rather than parametrised, because the two
        sides are separate code with separate counts -- which is why only one
        of them was held."""
        duplicated_parent = pl.LazyFrame({"id": [1, 1, 2]})

        result = join_key_uniqueness(
            CHILD,
            columns=["cid"],
            side="right",
            references={"p": duplicated_parent},
            parent="p",
            parent_columns=["id"],
        )
        side = result.details["right_uniqueness"]

        assert side["unique_count"] + side["duplicate_count"] == side["total_count"]
        assert side["duplicate_count"] == 1
        assert result.value == pytest.approx(2 / 3, abs=1e-4)


class TestTheJoinKeyThreshold:
    """A ratio exactly at the threshold passes, like every other bound."""

    def test_the_fixture_ratio_is_what_this_class_assumes(self):
        """Guard: three distinct keys in four rows."""
        assert join_key_uniqueness(CHILD, columns=["cid"], side="left").value == 0.75

    def test_exactly_at_the_threshold_passes(self):
        result = join_key_uniqueness(
            CHILD, columns=["cid"], side="left", threshold=0.75
        )

        assert result.error is None
        assert result.details["passed_threshold"] is True

    def test_a_hair_above_it_fails(self):
        result = join_key_uniqueness(
            CHILD, columns=["cid"], side="left", threshold=0.7500001
        )

        assert result.error is not None
        assert result.details["passed_threshold"] is False

    def test_below_it_passes(self):
        result = join_key_uniqueness(CHILD, columns=["cid"], side="left", threshold=0.7)

        assert result.error is None

    def test_omitting_it_reports_without_gating(self):
        """The behaviour the docstring promises for existing configs: the flag
        is still measured against 1.0, and nothing fails."""
        result = join_key_uniqueness(CHILD, columns=["cid"], side="left")

        assert result.error is None
        assert result.details["passed_threshold"] is False
        assert result.value == 0.75


class TestAParentThatIsNotAmongTheReferences:
    """One guard, four metrics, and only its empty-dict half was covered.

    A mistyped parent name leaves the references dict populated and simply
    without that key -- which is the case where a conjunction and a
    disjunction differ, and where the conjunction reaches `references[parent]`
    and raises `KeyError` from inside the metric.
    """

    REFERENCES = {"customers": PARENT}

    CALLS = [
        (join_cardinality, {}),
        (cardinality_match, {"expected": "many_to_one"}),
        (cardinality_violations, {"expected": "many_to_one"}),
        (cardinality_ratio, {}),
    ]

    @pytest.mark.parametrize(
        ("metric", "extra"), CALLS, ids=lambda v: getattr(v, "__name__", "")
    )
    def test_a_mistyped_parent_is_reported_not_raised(self, metric, extra):
        result = metric(
            CHILD,
            column="cid",
            references=self.REFERENCES,
            parent="custmers",
            parent_column="id",
            **extra,
        )

        assert result.value is None
        assert "custmers" in result.error

    @pytest.mark.parametrize(
        ("metric", "extra"), CALLS, ids=lambda v: getattr(v, "__name__", "")
    )
    def test_no_references_at_all_is_reported_the_same_way(self, metric, extra):
        result = metric(
            CHILD,
            column="cid",
            references={},
            parent="customers",
            parent_column="id",
            **extra,
        )

        assert result.value is None
        assert "customers" in result.error

    @pytest.mark.parametrize(
        ("metric", "extra"), CALLS, ids=lambda v: getattr(v, "__name__", "")
    )
    def test_the_right_parent_still_works(self, metric, extra):
        """Non-vacuity: the guard must not be refusing everything."""
        result = metric(
            CHILD,
            column="cid",
            references=self.REFERENCES,
            parent="customers",
            parent_column="id",
            **extra,
        )

        assert result.error is None


class TestTheSampleOfViolationsStaysWithinItsBudget:
    """`sample_size` is a display limit, and the parent side gets whatever the
    child side left of it -- which is a subtraction, and could as easily have
    been a sum."""

    #: Three duplicated keys on each side, so either alone can fill a budget
    #: of three and the two together cannot fit in one of four.
    DUPED_CHILD = pl.LazyFrame({"cid": [1, 1, 2, 2, 3, 3]})
    DUPED_PARENT = pl.LazyFrame({"id": [7, 7, 8, 8, 9, 9]})

    def _violations(self, sample_size: int):
        return cardinality_violations(
            self.DUPED_CHILD,
            column="cid",
            references={"p": self.DUPED_PARENT},
            parent="p",
            parent_column="id",
            expected="one_to_one",
            sample_size=sample_size,
        )

    @pytest.mark.parametrize("sample_size", [0, 2, 3, 4, 10])
    def test_the_sample_never_exceeds_the_budget(self, sample_size: int):
        result = self._violations(sample_size)

        assert len(result.details["violations"]) <= sample_size

    def test_both_sides_are_counted_whatever_the_budget(self):
        """The count is from the totals, not the sample, so a display
        parameter cannot move a `max:` threshold."""
        for sample_size in (0, 2, 3, 4, 10):
            result = self._violations(sample_size)

            assert result.value == 6, sample_size
            assert result.details["violation_type"] == "both_duplicates"

    def test_truncation_is_announced(self):
        assert self._violations(4).details["violations_truncated"] is True
        assert self._violations(10).details["violations_truncated"] is False


class TestWhereTheRelationshipBandsFall:
    """The label a reader gets for a fan-out ratio.

    The bands are fixed rather than configured, but they are what appears in a
    report, and every edge was undefended.
    """

    @pytest.mark.parametrize(
        ("ratio", "label"),
        [
            (0.0, "no child rows"),
            (1.0, "one-to-one"),
            (1.1, "one-to-one"),
            (1.2, "one-to-many (low)"),
            (10.0, "one-to-many (low)"),
            (10.1, "one-to-many (medium)"),
            (100.0, "one-to-many (medium)"),
            (100.1, "one-to-many (high)"),
        ],
    )
    def test_each_edge_belongs_to_the_band_below_it(self, ratio: float, label: str):
        assert _infer_relationship_type(ratio) == label

    def test_the_bands_are_all_distinct(self):
        """Two collapsing into one would still satisfy several rows above."""
        labels = {
            _infer_relationship_type(ratio) for ratio in (0.0, 1.0, 5.0, 50.0, 500.0)
        }

        assert len(labels) == 5, labels
