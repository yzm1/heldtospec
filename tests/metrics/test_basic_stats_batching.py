"""The batched path must give the same answer as the direct one.

Nine of the ten batchable metrics carry both a `__call__` and an
`expression`; the evaluator prefers `expression` and batching is the default,
so `expression` is what a user normally gets. The two disagreed.

`__call__` on the numeric metrics has always checked
`schema[col].is_numeric()` and returned None with a warning. `expression` was
handed a column name and nothing else, so it could not check anything::

    column_max  on a string column   batched -> 'gamma'   direct -> None
    column_mean on a date column     batched -> datetime(2024, 1, 1, 12, 0)
    column_sum  on a boolean column  batched -> 2

`scope: each_column` applies a metric to every column of the dataset, so
pointing a numeric metric at a string column is the ordinary case, not a
contrived one.

`column_percentile` was worse than inconsistent. `p` is declared
`required: True` and `__call__` requires it, but `expression` defaulted it to
50 - so a config naming the metric and forgetting the percentile got the
median, with no error and nothing in the result saying which percentile had
been computed.

The evaluator now passes the column's dtype alongside its name, and an
`expression` that cannot answer returns None, which declines batching for that
one metric and falls through to `__call__`.
"""

import datetime as dt
import inspect
import math

import polars as pl
import pytest

FRAMES = {
    "ints": pl.DataFrame({"v": [1, 2, 3, 4, 5]}),
    "floats": pl.DataFrame({"v": [1.5, 2.5, 3.5]}),
    "with_nulls": pl.DataFrame({"v": [1, None, 3, None, 5]}),
    "all_null": pl.DataFrame({"v": [None, None, None]}, schema={"v": pl.Int64}),
    "single": pl.DataFrame({"v": [7]}),
    "empty": pl.DataFrame({"v": []}, schema={"v": pl.Int64}),
    "duplicates": pl.DataFrame({"v": [1, 1, 1, 2]}),
    "strings": pl.DataFrame({"v": ["a", "b", "c"]}),
    "dates": pl.DataFrame({"v": [dt.date(2024, 1, 1), dt.date(2024, 1, 2)]}),
    "bools": pl.DataFrame({"v": [True, False, True]}),
}


def _batchable():
    """Discovered, not listed - a metric that gains an `expression` tomorrow
    is covered without anyone editing this file."""
    from heldtospec.metric_loader import discover_and_load_all_metrics
    from heldtospec.registry import get_all_metrics, get_metric_metadata

    discover_and_load_all_metrics()
    return [
        name
        for name in sorted(get_all_metrics())
        if getattr(get_metric_metadata(name), "can_batch", False)
    ]


def _params_for(name):
    return {"p": 50} if name == "column_percentile" else {}


def _same(left, right):
    if left is None or right is None:
        return left is right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        if isinstance(left, float) and math.isnan(left):
            return isinstance(right, float) and math.isnan(right)
        return abs(float(left) - float(right)) < 1e-9
    return left == right


class TestEveryBatchableMetricAgreesWithItself:
    def test_there_are_batchable_metrics_to_check(self):
        """Guards the rest of this class against passing vacuously."""
        assert len(_batchable()) >= 10

    @pytest.mark.parametrize("frame_name", sorted(FRAMES))
    def test_the_expression_matches_the_direct_call(self, frame_name):
        from heldtospec.registry import get_all_metrics

        frame = FRAMES[frame_name]
        dtype = frame.schema["v"]
        disagreements = []
        for name in _batchable():
            params = _params_for(name)
            func = get_all_metrics()[name]
            expression = inspect.unwrap(func).expression(col="v", dtype=dtype, **params)
            if expression is None:
                continue  # declined batching; the direct call is what runs
            direct = func(frame.lazy(), **params)
            direct = direct.value if hasattr(direct, "value") else direct
            batched = frame.lazy().select(expression.alias("r")).collect().item()
            if not _same(direct, batched):
                disagreements.append((name, direct, batched))
        assert not disagreements, disagreements


class TestANumericMetricDeclinesANonNumericColumn:
    @pytest.mark.parametrize(
        "metric",
        [
            "column_max",
            "column_mean",
            "column_median",
            "column_min",
            "column_percentile",
            "column_stddev",
            "column_sum",
        ],
    )
    @pytest.mark.parametrize("dtype", [pl.String, pl.Date, pl.Boolean])
    def test_it_returns_no_expression(self, metric, dtype):
        from heldtospec.registry import get_all_metrics

        _batchable()
        func = inspect.unwrap(get_all_metrics()[metric])
        assert func.expression(col="v", dtype=dtype, **_params_for(metric)) is None

    @pytest.mark.parametrize("dtype", [pl.Int64, pl.Float64])
    def test_a_numeric_column_still_batches(self, dtype):
        from heldtospec.registry import get_all_metrics

        _batchable()
        func = inspect.unwrap(get_all_metrics()["column_max"])
        assert func.expression(col="v", dtype=dtype) is not None

    def test_an_unknown_dtype_still_batches(self):
        """The evaluator passes None when it has no schema entry; refusing
        there would silently disable batching everywhere."""
        from heldtospec.registry import get_all_metrics

        _batchable()
        func = inspect.unwrap(get_all_metrics()["column_max"])
        assert func.expression(col="v", dtype=None) is not None

    @pytest.mark.parametrize(
        "metric",
        ["column_null_percentage", "column_uniqueness_percentage", "row_count"],
    )
    def test_a_dtype_agnostic_metric_batches_on_strings(self, metric):
        from heldtospec.registry import get_all_metrics

        _batchable()
        func = inspect.unwrap(get_all_metrics()[metric])
        assert func.expression(col="v", dtype=pl.String) is not None


class TestColumnPercentileNeedsItsPercentile:
    def test_no_p_means_no_expression(self):
        """It defaulted to 50 and quietly returned the median."""
        from heldtospec.registry import get_all_metrics

        _batchable()
        func = inspect.unwrap(get_all_metrics()["column_percentile"])
        assert func.expression(col="v", dtype=pl.Int64) is None

    def test_a_supplied_p_is_used(self):
        from heldtospec.registry import get_all_metrics

        _batchable()
        func = inspect.unwrap(get_all_metrics()["column_percentile"])
        frame = pl.DataFrame({"v": [1, 2, 3, 4, 5]}).lazy()
        expression = func.expression(col="v", dtype=pl.Int64, p=90)
        assert expression is not None
        assert frame.select(expression.alias("r")).collect().item() == pytest.approx(
            4.6
        )

    def test_the_run_reports_the_missing_argument(self, tmp_path):
        """End to end: it used to print 3.0 and exit 0."""
        import subprocess
        import sys

        pl.DataFrame({"a": [1, 2, 3, 4, 5]}).write_csv(tmp_path / "d.csv")
        config = tmp_path / "c.yaml"
        config.write_text(
            "sources:\n"
            "  - name: d\n"
            "    files: [{alias: main, path: d.csv}]\n"
            "validate:\n"
            "  - name: t\n"
            "    dataset: d\n"
            "    scope: each_column\n"
            "    columns:\n"
            "      a: [column_percentile]\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [sys.executable, "-m", "heldtospec.cli.main", "-c", str(config)],
            capture_output=True,
            text=True,
            cwd=tmp_path,
            timeout=300,
        )
        assert result.returncode != 0, result.stdout[-800:]
        assert "column_percentile" in result.stdout + result.stderr


class TestStringLengthsAreCountedInCharacters:
    """`column_*_length` counted bytes while `string_length_range` counted
    characters, so heldtospec contradicted itself on any non-ASCII column."""

    FRAME = pl.DataFrame({"v": ["naïve", "café"]})  # 5 and 4 chars; 6 and 5 bytes

    def test_the_reported_lengths_are_character_counts(self):
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_all_metrics

        discover_and_load_all_metrics()
        registry = get_all_metrics()
        frame = self.FRAME.lazy()
        assert registry["column_min_length"](frame).value == 4.0
        assert registry["column_max_length"](frame).value == 5.0
        assert registry["column_length_stats"](frame).value == pytest.approx(4.5)

    def test_the_details_agree_with_the_value(self):
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_all_metrics

        discover_and_load_all_metrics()
        details = get_all_metrics()["column_length_stats"](self.FRAME.lazy()).details
        assert details["min"] == 4
        assert details["max"] == 5

    def test_the_range_validator_and_the_length_metrics_do_not_contradict(self):
        """The point of the fix, stated as the contradiction it removes."""
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_all_metrics

        discover_and_load_all_metrics()
        registry = get_all_metrics()
        frame = self.FRAME.lazy()
        lowest = registry["column_min_length"](frame).value
        highest = registry["column_max_length"](frame).value
        outside = registry["string_length_range"](
            frame, min_length=int(lowest), max_length=int(highest)
        ).value
        assert outside == 0, (
            f"lengths reported as {lowest}-{highest}, yet {outside} value(s) "
            "fall outside that very range"
        )

    def test_ascii_is_unaffected(self):
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_all_metrics

        discover_and_load_all_metrics()
        frame = pl.DataFrame({"v": ["abc", "de"]}).lazy()
        assert get_all_metrics()["column_max_length"](frame).value == 3.0
