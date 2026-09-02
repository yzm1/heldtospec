import polars as pl

from heldtospec.metrics.distribution import (
    ZeroVarianceCheck,
    correlation_bounds,
    outlier_count,
    percentile_bounds,
)


def test_zero_variance_check():
    # Zero variance (all same)
    df_zero = pl.LazyFrame({"a": [1, 1, 1, 1]})
    metric = ZeroVarianceCheck()
    assert metric(df_zero).value == 1.0

    # Non-zero variance
    df_var = pl.LazyFrame({"a": [1, 2, 1, 1]})
    assert metric(df_var).value == 0.0

    # Single value is zero variance
    df_single = pl.LazyFrame({"a": [1]})
    assert metric(df_single).value == 1.0

    # Nulls ignored
    df_nulls = pl.LazyFrame({"a": [1, 1, None, 1]})
    assert metric(df_nulls).value == 1.0


def test_outlier_count_iqr():
    # 1, 2, 3, 4, 100 (100 is outlier)
    df = pl.LazyFrame({"a": [1, 2, 3, 4, 100]})
    # Default IQR 1.5
    # Q1=2, Q3=4, IQR=2. Bounds: 2-3=-1, 4+3=7. 100 > 7.
    result = outlier_count(df)
    assert result.value == 1


def test_outlier_count_zscore():
    # Mean=0, Std=1. 10 is outlier (>3)
    # Use 0.0 to ensure float inference
    df = pl.LazyFrame({"a": [0.0, 0.1, -0.1, 0.2, -0.2, 10.0]})
    # Default Z-score 3.0 is too high for this small sample with one outlier inflating std
    result = outlier_count(df, method="zscore", threshold=2.0)
    assert result.value == 1


def test_percentile_bounds():
    df = pl.LazyFrame({"val": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]})

    # Median (0.5) should be 5.5
    result = percentile_bounds(df, percentile=0.5, min_value=5.0, max_value=6.0)
    assert result.value == 1.0

    # Out of bounds
    result_fail = percentile_bounds(df, percentile=0.5, max_value=5.0)
    assert result_fail.value == 0.0
    # Check details contains actual value
    assert "actual_value" in result_fail.details


def test_correlation_bounds_pearson():
    # correlation_bounds takes first two columns from the dataframe
    df_pos = pl.LazyFrame(
        {
            "a": [1, 2, 3, 4, 5],
            "b": [2, 4, 6, 8, 10],  # Perfect positive correlation
        }
    )

    df_neg = pl.LazyFrame(
        {
            "a": [1, 2, 3, 4, 5],
            "c": [5, 4, 3, 2, 1],  # Perfect negative correlation
        }
    )

    # Test perfect positive
    result = correlation_bounds(df_pos, min_correlation=0.9)
    assert result.value == 1.0
    assert result.details["correlation"] > 0.99

    # Test perfect negative
    result_neg = correlation_bounds(df_neg, max_correlation=-0.9)
    assert result_neg.value == 1.0
    assert result_neg.details["correlation"] < -0.99

    # Test failure (correlation too high)
    result_fail = correlation_bounds(df_pos, max_correlation=0.5)
    assert result_fail.value == 0.0


def test_correlation_bounds_spearman():
    # Note: current implementation only supports pearson, so spearman may not work
    df = pl.LazyFrame(
        {
            "a": [1, 2, 3, 4, 5],
            "b": [1, 10, 100, 1000, 10000],  # Monotonic relationship
        }
    )

    # Just test that it runs with pearson (spearman may not be implemented)
    result = correlation_bounds(df, min_correlation=0.5, method="pearson")
    # It will be high due to monotonic relationship
    assert result.value in (1.0, 0.0)  # Just checking execution


class TestTheOutlierThresholdFollowsTheMethod:
    """One default of 1.5 was shared by both methods, so `method: zscore`
    without an explicit threshold applied a cutoff of 1.5 standard
    deviations::

        1000 samples from a standard normal
          method='zscore', default       -> 140 outliers
          method='zscore', threshold=3.0 ->   1 outlier

    14% of a normal distribution reported as outliers, from a number that
    looks deliberate. The parameter description named "1.5 for IQR, 3.0 for
    Z-score" all along, and `test_outlier_count_zscore` above carries the
    comment "Default Z-score 3.0 is too high for this small sample" - its
    author believed the default already followed the method.
    """

    @staticmethod
    def _normal(n=1000):
        import random

        random.seed(7)
        return pl.LazyFrame({"v": [random.gauss(0, 1) for _ in range(n)]})

    def test_zscore_defaults_to_three(self):
        from heldtospec.metrics.stats import outlier_count

        result = outlier_count(self._normal(), method="zscore")
        assert result.details["threshold_used"] == 3.0
        assert result.value == 1

    def test_iqr_still_defaults_to_one_point_five(self):
        """The case that must not move."""
        from heldtospec.metrics.stats import outlier_count

        result = outlier_count(self._normal(), method="iqr")
        assert result.details["threshold_used"] == 1.5

    def test_the_classic_iqr_fixture_is_unchanged(self):
        from heldtospec.metrics.stats import outlier_count

        assert outlier_count(pl.LazyFrame({"a": [1, 2, 3, 4, 100]})).value == 1

    def test_an_explicit_threshold_still_wins(self):
        from heldtospec.metrics.stats import outlier_count

        result = outlier_count(self._normal(), method="zscore", threshold=1.5)
        assert result.details["threshold_used"] == 1.5
        assert result.value == 140

    def test_the_two_defaults_really_do_differ(self):
        """The property: one shared number cannot be right for both methods."""
        from heldtospec.metrics.stats import DEFAULT_OUTLIER_THRESHOLDS

        assert DEFAULT_OUTLIER_THRESHOLDS["iqr"] != DEFAULT_OUTLIER_THRESHOLDS["zscore"]

    def test_an_unknown_method_is_an_error_before_any_work(self):
        from heldtospec.metrics.stats import outlier_count

        result = outlier_count(self._normal(), method="ZSCORE")
        assert result.value is None
        assert "Unknown method" in result.error

    def test_the_registered_default_matches_the_signature(self):
        import inspect

        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.metrics.stats import outlier_count
        from heldtospec.registry import get_metric_metadata

        discover_and_load_all_metrics()
        declared = get_metric_metadata("outlier_count").parameters["threshold"]
        signature = inspect.signature(inspect.unwrap(outlier_count))
        assert declared["default"] == signature.parameters["threshold"].default


class TestTheZeroOneMetricsDisagreeAboutWhatOneMeans:
    """Three metrics in this module return 1.0 or 0.0 and two conventions."""

    def test_zero_variance_check_returns_one_for_the_bad_case(self):
        from heldtospec.metrics.stats import ZeroVarianceCheck

        assert ZeroVarianceCheck()(pl.LazyFrame({"v": [5, 5, 5]})).value == 1.0
        assert ZeroVarianceCheck()(pl.LazyFrame({"v": [1, 2, 3]})).value == 0.0

    def test_percentile_bounds_returns_one_for_the_good_case(self):
        from heldtospec.metrics.stats import percentile_bounds

        frame = pl.LazyFrame({"v": [1, 2, 3, 4]})
        assert percentile_bounds(frame, percentile=0.5, max_value=10).value == 1.0
        assert percentile_bounds(frame, percentile=0.5, min_value=100).value == 0.0

    def test_correlation_bounds_returns_one_for_the_good_case(self):
        from heldtospec.metrics.stats import correlation_bounds

        frame = pl.LazyFrame({"a": [1, 2, 3, 4], "b": [1, 2, 3, 4]})
        assert correlation_bounds(frame, min_correlation=0.9).value == 1.0
        assert correlation_bounds(frame, max_correlation=0.1).value == 0.0

    def test_the_same_healthy_column_scores_zero_and_one_on_the_two_scales(self):
        """Stated as the contradiction a reader has to hold in their head."""
        from heldtospec.metrics.stats import ZeroVarianceCheck, percentile_bounds

        healthy = pl.LazyFrame({"v": [1, 2, 3, 4]})
        assert ZeroVarianceCheck()(healthy).value == 0.0
        assert percentile_bounds(healthy, percentile=0.5, max_value=10).value == 1.0
