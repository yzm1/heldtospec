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
