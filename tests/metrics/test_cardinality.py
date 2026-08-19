import polars as pl
import pytest

from quivra.metric_result import MetricResult
from quivra.metrics.cross_table import (
    cardinality_match,
    cardinality_violations,
    join_cardinality,
)
from quivra.metrics.cross_table.cardinality import _get_cardinality


# Helpers to create LazyFrames
def make_child_1_1():
    return pl.DataFrame({"fk": [1, 2, 3, 4]}).lazy()


def make_child_N_1():
    return pl.DataFrame({"fk": [1, 1, 2, 3]}).lazy()  # '1' is duplicated


def make_child_1_N():
    return pl.DataFrame({"fk": [1, 2, 3]}).lazy()


def make_child_N_M():
    return pl.DataFrame({"fk": [1, 1, 2, 3]}).lazy()


def make_parent_1_1():
    return pl.DataFrame({"pk": [1, 2, 3, 4, 5]}).lazy()


def make_parent_N_1():
    return pl.DataFrame({"pk": [1, 2, 3, 4, 5]}).lazy()


def make_parent_1_N():
    return pl.DataFrame({"pk": [1, 1, 2, 3]}).lazy()  # '1' is duplicated (bad PK)


def make_parent_N_M():
    return pl.DataFrame({"pk": [1, 1, 2, 3]}).lazy()


@pytest.fixture
def run_cardinality_test():
    def _run(metric_fn, child, parent, **kwargs):
        refs = {"parent_table": parent}
        return metric_fn(
            child,
            column="fk",
            references=refs,
            parent="parent_table",
            parent_column="pk",
            **kwargs,
        )

    return _run


def test_get_cardinality_helper():
    # 1:1
    res = _get_cardinality(make_child_1_1(), "fk", make_parent_1_1(), "pk")
    assert res == ("one_to_one", True, True)

    # N:1 (Many-to-One)
    res = _get_cardinality(make_child_N_1(), "fk", make_parent_N_1(), "pk")
    assert res == ("many_to_one", False, True)

    # 1:N (One-to-Many)
    res = _get_cardinality(make_child_1_N(), "fk", make_parent_1_N(), "pk")
    assert res == ("one_to_many", True, False)

    # N:M (Many-to-Many)
    res = _get_cardinality(make_child_N_M(), "fk", make_parent_N_M(), "pk")
    assert res == ("many_to_many", False, False)


def test_join_cardinality_metric(run_cardinality_test):
    # Test 1:1
    result = run_cardinality_test(join_cardinality, make_child_1_1(), make_parent_1_1())
    assert result.value == 1.0
    assert result.details["cardinality"] == "one_to_one"

    # Test N:1
    result = run_cardinality_test(join_cardinality, make_child_N_1(), make_parent_N_1())
    assert result.details["cardinality"] == "many_to_one"


def test_cardinality_match_metric(run_cardinality_test):
    # Match
    result = run_cardinality_test(
        cardinality_match, make_child_N_1(), make_parent_N_1(), expected="many_to_one"
    )
    assert result.value == 1.0
    assert result.details["actual"] == "many_to_one"

    # Mismatch (Expected 1:1, Got N:1)
    result = run_cardinality_test(
        cardinality_match, make_child_N_1(), make_parent_N_1(), expected="one_to_one"
    )
    assert result.value == 0.0
    assert result.details["actual"] == "many_to_one"


def test_cardinality_violations_metric(run_cardinality_test):
    # Case: Expected One-to-One, but Child has duplicates (N:1 case)
    # Child: [1, 1, 2, 3] -> Duplicate '1'
    result = run_cardinality_test(
        cardinality_violations,
        make_child_N_1(),
        make_parent_N_1(),
        expected="one_to_one",
    )
    assert result.value == 1
    assert result.details["violation_type"] == "child_duplicates"
    assert 1 in result.details["violations"]

    # Case: Expected One-to-One, but Parent has duplicates (1:N case)
    # Parent: [1, 1, 2, 3] -> Duplicate '1'
    result = run_cardinality_test(
        cardinality_violations,
        make_child_1_N(),
        make_parent_1_N(),
        expected="one_to_one",
    )
    assert result.value == 1
    assert result.details["violation_type"] == "parent_duplicates"
    assert 1 in result.details["violations"]

    # Case: Expected One-to-One, but BOTH have duplicates (N:M case)
    result = run_cardinality_test(
        cardinality_violations,
        make_child_N_M(),
        make_parent_N_M(),
        expected="one_to_one",
    )
    # Should catch child duplicates first, then parent if sample size not met
    # With sample_size=10, it should catch both
    assert result.value >= 1
    assert result.details["violation_type"] == "both_duplicates"


class TestTheViolationCountIsNotTheSampleSize:
    """`value` was `len(violations)`, and `violations` is capped at
    `sample_size`, so the metric reported the size of its own sample::

        50 offending keys, sample_size=10  -> value 10
        50 offending keys, sample_size=5   -> value  5
        50 offending keys, sample_size=100 -> value 50

    A reader could not tell 10 violations from 10,000, and raising a display
    parameter could push a `max:` threshold from passing to failing.
    """

    def _run(self, sample_size, distinct_keys=50):
        import polars as pl

        from quivra.metrics.cross_table import cardinality_violations

        child = pl.DataFrame({"fk": sorted(list(range(distinct_keys)) * 2)})
        parent = pl.DataFrame({"id": list(range(distinct_keys))})
        return cardinality_violations(
            child.lazy(),
            "fk",
            {"p": parent.lazy()},
            "p",
            "id",
            expected="one_to_one",
            sample_size=sample_size,
        )

    @pytest.mark.parametrize("sample_size", [1, 5, 10, 50, 100])
    def test_the_count_does_not_move_with_the_sample_size(self, sample_size):
        assert self._run(sample_size).value == 50

    @pytest.mark.parametrize("sample_size", [5, 10, 100])
    def test_the_listed_sample_is_still_capped(self, sample_size):
        result = self._run(sample_size)
        assert len(result.details["violations"]) == min(sample_size, 50)

    @pytest.mark.parametrize(
        ("sample_size", "truncated"), [(5, True), (10, True), (50, False), (100, False)]
    )
    def test_truncation_is_declared(self, sample_size, truncated):
        assert self._run(sample_size).details["violations_truncated"] is truncated

    def test_clean_data_still_reports_zero(self):
        """The case that must stay quiet."""
        import polars as pl

        from quivra.metrics.cross_table import cardinality_violations

        result = cardinality_violations(
            pl.DataFrame({"fk": list(range(50))}).lazy(),
            "fk",
            {"p": pl.DataFrame({"id": list(range(50))}).lazy()},
            "p",
            "id",
            expected="one_to_one",
        )
        assert result.value == 0
        assert result.details["violations"] == []
        assert result.details["violations_truncated"] is False

    def test_the_parent_side_is_counted_even_when_the_child_filled_the_sample(self):
        """The old guard was `if parent_must_be_unique and len(violations) <
        sample_size`, so a child that filled the sample stopped the parent
        being counted at all."""
        import polars as pl

        from quivra.metrics.cross_table import cardinality_violations

        child = pl.DataFrame({"fk": sorted(list(range(20)) * 2)})
        parent = pl.DataFrame({"id": sorted(list(range(20)) * 3)})
        result = cardinality_violations(
            child.lazy(),
            "fk",
            {"p": parent.lazy()},
            "p",
            "id",
            expected="one_to_one",
            sample_size=5,
        )
        assert result.value == 40, result.details
        assert result.details["violation_type"] == "both_duplicates"


class TestAnUnknownExpectedCardinalityIsAConfigError:
    """`expected` was a free string compared with `==`, so a typo returned 0.0
    - indistinguishable from a genuine mismatch, and reported as a data
    problem."""

    def _match(self, expected):
        import polars as pl

        from quivra.metrics.cross_table import cardinality_match

        return cardinality_match(
            pl.DataFrame({"fk": [1, 2]}).lazy(),
            "fk",
            {"p": pl.DataFrame({"id": [1, 2]}).lazy()},
            "p",
            "id",
            expected=expected,
        )

    @pytest.mark.parametrize("expected", ["one_to_1", "1:1", "ONE_TO_ONE", "", "N:1"])
    def test_a_typo_is_an_error_not_a_failed_check(self, expected):
        result = self._match(expected)
        assert result.value is None
        assert "Unknown cardinality" in result.error
        assert "one_to_one, one_to_many, many_to_one, many_to_many" in result.error

    @pytest.mark.parametrize(
        "expected", ["one_to_one", "one_to_many", "many_to_one", "many_to_many"]
    )
    def test_every_documented_value_is_accepted(self, expected):
        """Guards against the vocabulary and the parameter docs drifting."""
        assert self._match(expected).error is None

    def test_a_genuine_mismatch_still_reports_zero(self):
        """The case that must stay as it was."""
        import polars as pl

        from quivra.metrics.cross_table import cardinality_match

        result = cardinality_match(
            pl.DataFrame({"fk": [1, 1, 2]}).lazy(),
            "fk",
            {"p": pl.DataFrame({"id": [1, 2]}).lazy()},
            "p",
            "id",
            expected="one_to_one",
        )
        assert result.value == 0.0
        assert result.error is None
        assert result.details["actual"] == "many_to_one"

    def test_violations_rejects_an_unknown_expected_too(self):
        import polars as pl

        from quivra.metrics.cross_table import cardinality_violations

        result = cardinality_violations(
            pl.DataFrame({"fk": [1, 2]}).lazy(),
            "fk",
            {"p": pl.DataFrame({"id": [1, 2]}).lazy()},
            "p",
            "id",
            expected="one_to_1",
        )
        assert result.value is None
        assert "Unknown cardinality" in result.error


class TestTheRatioNeverFallsBetweenZeroAndOne:
    """The docstring claimed "Ratio < 1.0 indicates incomplete FK coverage".
    The formula is child rows over distinct child FK values, so that cannot
    happen - and two branches of `_infer_relationship_type` were unreachable.
    """

    def _ratio(self, child_fks, parent_ids):
        import polars as pl

        from quivra.metrics.cross_table import cardinality_ratio

        return cardinality_ratio(
            pl.DataFrame({"fk": child_fks}, schema={"fk": pl.Int64}).lazy(),
            "fk",
            {"p": pl.DataFrame({"id": parent_ids}, schema={"id": pl.Int64}).lazy()},
            "p",
            "id",
        )

    @pytest.mark.parametrize(
        "child_fks",
        [[1, 2, 3], [1], [1, 1, 2], [1, 1, 1, 1], [1, 2, 3, 4, 5], [7, 7, 8]],
    )
    def test_a_non_empty_child_never_produces_a_ratio_below_one(self, child_fks):
        assert self._ratio(child_fks, [1, 2, 3, 4, 5, 7, 8]).value >= 1.0

    def test_an_empty_child_is_named_rather_than_called_sparse(self):
        result = self._ratio([], [1, 2, 3])
        assert result.value == 0.0
        assert result.details["relationship_type"] == "no child rows"

    def test_parent_coverage_carries_the_signal_the_ratio_cannot(self):
        """Two orders against five customers: ratio 1.0, coverage 0.4."""
        result = self._ratio([101, 102], [101, 102, 103, 104, 105])
        assert result.value == 1.0
        assert result.details["parent_coverage"] == 0.4

    def test_full_coverage_is_one(self):
        result = self._ratio([1, 2, 3], [1, 2, 3])
        assert result.details["parent_coverage"] == 1.0

    def test_coverage_is_none_when_the_parent_is_empty(self):
        result = self._ratio([1, 2], [])
        assert result.details["parent_coverage"] is None
