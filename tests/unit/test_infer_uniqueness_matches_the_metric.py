"""Inference and the metric measured different quantities.

`analyze_uniqueness` was `series.n_unique() / len(series)`;
`column_uniqueness_percentage` decrements the null stratum out of `n_unique()`
and divides by the *non-null* count. They agree whenever every value is distinct,
which is why it went unnoticed:

    [1, 1, None]          metric  50.0%   inference 66.7%
    [1, 1, 1, None, None] metric  33.3%   inference 40.0%

`infer/generator.py` writes `column_uniqueness_percentage: {min: ratio * 100}`
for any column above 0.99, so the mismatch bites exactly where a column is judged
a key candidate.
"""

import polars as pl
import pytest

from heldtospec.infer.uniqueness import analyze_uniqueness
from heldtospec.metric_loader import discover_and_load_all_metrics


@pytest.fixture(scope="module")
def uniqueness_metric():
    discover_and_load_all_metrics()
    from heldtospec.registry import _REGISTRY

    return _REGISTRY["column_uniqueness_percentage"].callable


def _metric(fn, data):
    return fn(pl.DataFrame({"c": data}, schema={"c": pl.Int64}).lazy()).value


def _infer(data):
    return analyze_uniqueness(pl.Series("c", data, dtype=pl.Int64)) * 100


@pytest.mark.parametrize(
    "data",
    [
        [1, 2, 3, None],
        [1, 1, None],
        [1, 1, 1, None, None],
        [1, 2, 3, 4],
        [5] * 10,
        list(range(50)) + [None] * 3,
    ],
    ids=[
        "distinct-with-null",
        "dup-with-null",
        "mostly-dup",
        "all-distinct",
        "constant",
        "many-distinct-few-nulls",
    ],
)
def test_inference_and_the_metric_report_the_same_number(uniqueness_metric, data):
    assert _infer(data) == pytest.approx(_metric(uniqueness_metric, data), abs=0.005)


class TestTheGeneratedThresholdHoldsOnItsOwnData:
    """120 rows, one duplicate and one null: inference scored 0.9917 and wrote
    `min: 99.17` while the metric reports 99.16."""

    @staticmethod
    def _shape():
        return list(range(118)) + [0] + [None]

    def test_the_threshold_is_not_above_what_the_metric_reports(
        self, uniqueness_metric
    ):
        data = self._shape()
        ratio = analyze_uniqueness(pl.Series("c", data, dtype=pl.Int64))
        threshold = 100.0 if ratio == 1.0 else ratio * 100
        assert _metric(uniqueness_metric, data) >= threshold

    def test_a_fully_unique_column_still_gets_a_hundred(self, uniqueness_metric):
        data = list(range(50))
        assert _infer(data) == 100.0
        assert _metric(uniqueness_metric, data) == 100.0


class TestEdgeCases:
    def test_an_empty_column_does_not_divide_by_zero(self):
        assert analyze_uniqueness(pl.Series("c", [], dtype=pl.Int64)) == 0.0

    def test_an_all_null_column_does_not_divide_by_zero(self):
        assert analyze_uniqueness(pl.Series("c", [None, None], dtype=pl.Int64)) == 0.0

    def test_an_all_null_column_is_not_treated_as_a_key_candidate(self):
        """No data cannot support a uniqueness threshold."""
        assert analyze_uniqueness(pl.Series("c", [None] * 5, dtype=pl.Int64)) <= 0.99

    def test_the_metric_does_not_report_perfection_without_values(
        self, uniqueness_metric
    ):
        assert _metric(uniqueness_metric, [None, None]) is None
