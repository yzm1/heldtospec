"""Four silent defects in the fixtures we hand to plugin authors.

`heldtospec.testing` ships data generators so that people writing plugins can
build frames to test against. Nothing in this repository tested them, and a
generator that quietly produces data other than what it was asked for is a
bad failure: the caller's assertions still run, still pass, and describe a
frame that was never built.

All four were found by reading the generators and checking the output against
the argument that was supposed to produce it.

**Nulls that were not independent.** `generate_dataframe_with_nulls` passed
one `seed` to every column, so `random.Random(seed).sample(range(rows), k)`
drew *the same indices* each time the fraction matched. Two columns at 0.5
over ten rows nulled the same five rows, so five rows carried a null instead
of the seven or eight that independent draws give -- and a plugin author
testing "rows with any null" measured the wrong thing entirely. Each column
now gets its own offset seed, which keeps the whole call deterministic.

**A null fraction for a column that does not exist.** `null_columns={"amont":
0.5}` returned the frame unchanged and said nothing, so the test that
followed asserted on data with none of the property it had asked for.

**A dtype that changed under the nulls.** `pl.Series(name, values)` infers,
and a fully-nulled Int64 column infers as `Null`. Same in
`create_sample_dataframe`, where it is starker still: the caller declares
`{"id": "int"}` and got a `Null` column back at `nulls=1.0` -- the one place
the type was stated outright is the place it was dropped.

Fixture note: the independence test uses two columns at the *same* fraction
over the *same* rows, because that is the only configuration where the
correct and the buggy answer differ. At different fractions the masks differ
anyway, and the test would pass against the defect.

Three of the module's mutants are equivalent and are left alone. Both
`null_fraction <= 0` and `null_count > 0` guard work that does nothing when
the guard is false -- `sample(range(rows), 0)` returns `[]`, and rebuilding a
series from its own values with its own dtype returns an equal series -- so
widening either changes the route and not the answer. And `seed + offset`
mutated to `seed - offset` still gives every column a distinct seed, which is
the whole of what the offset is for; pinning exact draws to a seed number
would kill it, but that would be asserting an implementation detail rather
than the reproducibility the seed actually promises.
"""

from __future__ import annotations

from collections import Counter
from datetime import date

import polars as pl
import pytest

from heldtospec.testing import (
    create_sample_dataframe,
    generate_categorical_column,
    generate_dataframe_with_nulls,
    generate_date_column,
    generate_null_column,
    generate_numeric_column,
    generate_string_column,
)


def _null_positions(series: pl.Series) -> list[int]:
    return [index for index, value in enumerate(series.to_list()) if value is None]


class TestNullsInjectedAcrossColumns:
    FRAME = pl.DataFrame({"a": list(range(10)), "b": list(range(10, 20))})

    def test_two_columns_at_the_same_rate_do_not_null_the_same_rows(self):
        """The defect. One shared seed made the two masks identical, which is
        the strongest possible correlation and the least useful fixture."""
        out = generate_dataframe_with_nulls(self.FRAME, {"a": 0.5, "b": 0.5}, seed=7)

        assert _null_positions(out["a"]) != _null_positions(out["b"])

    def test_and_so_more_rows_carry_a_null_than_either_column_has(self):
        """The consequence stated as the quantity a caller would measure:
        with identical masks exactly five of ten rows carried a null, which
        is what a test of 'any null in the row' would have been reading."""
        out = generate_dataframe_with_nulls(self.FRAME, {"a": 0.5, "b": 0.5}, seed=7)

        rows_with_a_null = sum(
            1 for row in out.iter_rows() if any(value is None for value in row)
        )

        assert rows_with_a_null > len(_null_positions(out["a"]))

    def test_the_same_seed_still_gives_the_same_frame(self):
        """Decorrelating the columns must not cost reproducibility -- that is
        what the seed is for."""
        first = generate_dataframe_with_nulls(self.FRAME, {"a": 0.5}, seed=7)
        second = generate_dataframe_with_nulls(self.FRAME, {"a": 0.5}, seed=7)

        assert first.equals(second)

    def test_a_different_seed_gives_a_different_frame(self):
        """Non-vacuity for the test above: equality there is the seed
        working, not the generator ignoring it."""
        first = generate_dataframe_with_nulls(self.FRAME, {"a": 0.5}, seed=7)
        second = generate_dataframe_with_nulls(self.FRAME, {"a": 0.5}, seed=8)

        assert not first.equals(second)

    def test_a_column_the_frame_does_not_have_is_refused(self):
        """It used to return the frame unchanged and say nothing."""
        with pytest.raises(ValueError) as raised:
            generate_dataframe_with_nulls(self.FRAME, {"amont": 0.5})

        assert "amont" in str(raised.value)
        assert "'a', 'b'" in str(raised.value)

    def test_columns_not_named_are_left_alone(self):
        out = generate_dataframe_with_nulls(self.FRAME, {"a": 0.5}, seed=7)

        assert _null_positions(out["b"]) == []
        assert _null_positions(out["a"]) != []

    def test_a_lazyframe_is_collected_first(self):
        out = generate_dataframe_with_nulls(self.FRAME.lazy(), {"a": 0.5}, seed=7)

        assert isinstance(out, pl.DataFrame)


class TestTheDtypeSurvivesTheNulls:
    def test_a_fully_nulled_column_keeps_its_type(self):
        """`pl.Series(name, [None, None, None])` infers `Null`, which is not
        an Int64 column that happens to be empty."""
        column = pl.Series("a", [1, 2, 3])

        assert generate_null_column(column, 1.0, seed=1).dtype == pl.Int64

    def test_a_partly_nulled_column_does_too(self):
        column = pl.Series("d", [date(2020, 1, 1), date(2020, 1, 2)])

        assert generate_null_column(column, 0.5, seed=1).dtype == pl.Date

    def test_no_nulls_returns_the_column_unchanged(self):
        column = pl.Series("a", [1, 2, 3])

        assert generate_null_column(column, 0.0).equals(column)

    def test_a_fraction_outside_the_unit_interval_is_refused(self):
        with pytest.raises(ValueError):
            generate_null_column(pl.Series("a", [1]), 1.5)

    def test_a_declared_type_survives_a_fully_nulled_sample_frame(self):
        """Starker than the case above: the caller *stated* the type, and it
        was the argument that got dropped."""
        frame = create_sample_dataframe(
            rows=4, columns={"id": "int", "when": "date"}, nulls=1.0, seed=1
        )

        assert dict(frame.collect_schema()) == {"id": pl.Int64, "when": pl.Date}

    def test_every_declared_type_is_the_type_that_comes_back(self):
        frame = create_sample_dataframe(
            rows=4,
            columns={
                "i": "int",
                "f": "float",
                "s": "str",
                "b": "bool",
                "d": "date",
            },
            seed=1,
        )

        assert dict(frame.collect_schema()) == {
            "i": pl.Int64,
            "f": pl.Float64,
            "s": pl.String,
            "b": pl.Boolean,
            "d": pl.Date,
        }

    def test_a_type_the_generator_does_not_know_is_refused(self):
        with pytest.raises(ValueError) as raised:
            create_sample_dataframe(rows=2, columns={"x": "complex"})

        assert "complex" in str(raised.value)


class TestWhatEachGeneratorWasAskedFor:
    """The arguments that shape a column, checked against the column."""

    def test_a_numeric_column_stays_inside_its_bounds(self):
        values = generate_numeric_column("v", 200, min_val=5.0, max_val=6.0, seed=1)

        assert all(5.0 <= value <= 6.0 for value in values.to_list())

    def test_an_int_column_is_an_int_column(self):
        assert generate_numeric_column("v", 5, dtype="int", seed=1).dtype == pl.Int64
        assert generate_numeric_column("v", 5, seed=1).dtype == pl.Float64

    def test_inverted_bounds_are_refused(self):
        with pytest.raises(ValueError):
            generate_numeric_column("v", 5, min_val=10.0, max_val=1.0)

    def test_an_unknown_dtype_is_refused(self):
        with pytest.raises(ValueError):
            generate_numeric_column("v", 5, dtype="decimal")  # type: ignore[arg-type]

    def test_a_string_column_drawn_from_categories_uses_only_those(self):
        values = generate_string_column("s", 50, categories=["x", "y"], seed=1)

        assert set(values.to_list()) == {"x", "y"}

    def test_a_string_column_without_categories_has_the_stated_length(self):
        values = generate_string_column("s", 20, length=3, seed=1)

        assert {len(value) for value in values.to_list()} == {3}

    def test_empty_categories_are_refused(self):
        with pytest.raises(ValueError):
            generate_string_column("s", 5, categories=[])

    def test_dates_fall_inside_the_stated_range(self):
        values = generate_date_column(
            "d", 50, start_date=date(2021, 3, 1), end_date=date(2021, 3, 5), seed=1
        )

        assert all(
            date(2021, 3, 1) <= value <= date(2021, 3, 5) for value in values.to_list()
        )

    def test_a_range_of_one_day_yields_that_day(self):
        """The boundary: `randint(0, 0)` must still produce the day itself
        rather than an empty or out-of-range draw."""
        values = generate_date_column(
            "d", 5, start_date=date(2021, 3, 1), end_date=date(2021, 3, 1), seed=1
        )

        assert set(values.to_list()) == {date(2021, 3, 1)}

    def test_an_inverted_date_range_is_refused(self):
        with pytest.raises(ValueError):
            generate_date_column(
                "d", 5, start_date=date(2022, 1, 1), end_date=date(2021, 1, 1)
            )

    def test_a_weighted_categorical_follows_its_weights(self):
        """A large enough sample that the weights and a uniform draw cannot
        be confused: 0.9/0.1 over 400 rows."""
        values = generate_categorical_column(
            "c", 400, categories=["hot", "cold"], distribution=[0.9, 0.1], seed=1
        ).to_list()

        assert values.count("hot") > values.count("cold") * 3

    def test_a_distribution_of_the_wrong_length_is_refused(self):
        with pytest.raises(ValueError):
            generate_categorical_column("c", 5, ["a", "b"], distribution=[1.0])

    def test_a_distribution_that_does_not_sum_to_one_is_refused(self):
        with pytest.raises(ValueError):
            generate_categorical_column("c", 5, ["a", "b"], distribution=[0.5, 0.2])

    def test_a_non_finite_weight_is_refused(self):
        """`random.choices` accepts `inf` and returns that category always,
        which is a distribution nobody asked for."""
        with pytest.raises(ValueError):
            generate_categorical_column(
                "c", 5, ["a", "b"], distribution=[float("inf"), 0.0]
            )

    def test_a_negative_row_count_is_refused_by_every_generator(self):
        with pytest.raises(ValueError):
            generate_numeric_column("v", -1)
        with pytest.raises(ValueError):
            generate_string_column("s", -1)
        with pytest.raises(ValueError):
            generate_date_column("d", -1)
        with pytest.raises(ValueError):
            generate_categorical_column("c", -1, ["a"])
        with pytest.raises(ValueError):
            create_sample_dataframe(rows=-1)


class TestTheBoundariesOfEachArgument:
    """Where a validation guard sits, one value either side of it.

    The first pass wrote the errors and skipped the edges, so every `rows <
    0` survived widening to `rows <= 0` -- a generator that refuses to build
    an empty frame, which is one of the more useful frames to test against.
    """

    def test_zero_rows_is_a_frame_not_an_error(self):
        assert generate_numeric_column("v", 0).len() == 0
        assert generate_string_column("s", 0).len() == 0
        assert generate_date_column("d", 0).len() == 0
        assert generate_categorical_column("c", 0, ["a"]).len() == 0
        assert create_sample_dataframe(rows=0).collect().height == 0

    def test_a_single_valued_range_is_a_range(self):
        """`min_val > max_val` is the error; `min_val == max_val` is a
        constant column, which is a legitimate thing to want."""
        values = generate_numeric_column("v", 5, min_val=3.0, max_val=3.0, seed=1)

        assert set(values.to_list()) == {3.0}

    def test_a_length_of_zero_is_the_empty_string(self):
        assert set(generate_string_column("s", 3, length=0, seed=1).to_list()) == {""}

    def test_no_distribution_means_a_uniform_one(self):
        """The default is computed, not delegated, so it is worth checking
        that it is uniform rather than merely accepted. 600 draws over three
        categories: uniform lands near 200 each and nothing else does."""
        counts = Counter(
            generate_categorical_column("c", 600, ["a", "b", "c"], seed=1).to_list()
        )

        assert set(counts) == {"a", "b", "c"}
        assert all(150 < count < 250 for count in counts.values())

    def test_a_weight_of_zero_is_allowed_and_excludes_its_category(self):
        """Zero is not a negative weight. Refusing it would remove the only
        way to ask for a category that exists in the schema and never in the
        data -- which is a case worth generating."""
        values = generate_categorical_column(
            "c", 200, ["a", "b"], distribution=[1.0, 0.0], seed=1
        )

        assert set(values.to_list()) == {"a"}

    def test_a_negative_weight_is_refused_even_when_the_total_is_one(self):
        """`[1.5, -0.5]` sums to exactly 1.0, so the sum check cannot catch
        it, and `random.choices` accepts negative weights without complaint
        and returns a distribution nobody asked for. The sign check is the
        only thing standing between the caller and that."""
        with pytest.raises(ValueError):
            generate_categorical_column("c", 5, ["a", "b"], distribution=[1.5, -0.5])
