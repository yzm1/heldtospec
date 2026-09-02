import polars as pl
import pytest

from heldtospec.metrics.stats import (
    column_entropy,
    column_kurtosis,
    column_skewness,
    correlation_bounds,
    outlier_count,
    percentile_bounds,
)


def test_outlier_count_iqr():
    # 1, 2, 3, 4, 5, 100
    # Q1=2, Q3=5 (approx). IQR=3.
    # Upper = 5 + 1.5*3 = 9.5.
    # 100 is outlier.
    df = pl.LazyFrame({"a": [1, 2, 3, 4, 5, 100]})
    result = outlier_count(df, method="iqr", threshold=1.5)
    assert result.value == 1


def test_outlier_count_zscore():
    # Mean=0, Std=1.
    # 10 is outlier (> 3).
    df = pl.LazyFrame({"a": [0.0, 0.1, -0.1, 0.2, -0.2, 10.0]})
    result = outlier_count(df, method="zscore", threshold=2.0)
    assert result.value == 1


def test_percentile_bounds():
    df = pl.LazyFrame({"a": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]})
    # P90 is 9 or 10 depending on interpolation.
    # Let's say P50 is 5.5.

    # Check P50 is between 4 and 6
    result = percentile_bounds(df, percentile=0.5, min_value=4, max_value=6)
    assert result.value == 1.0

    # Check P50 is > 10 (Fail)
    result = percentile_bounds(df, percentile=0.5, min_value=10)
    assert result.value == 0.0


def test_correlation_bounds():
    df = pl.LazyFrame(
        {
            "a": [1, 2, 3, 4, 5],
            "b": [2, 4, 6, 8, 10],  # Perfect correlation 1.0
        }
    )

    result = correlation_bounds(df, min_correlation=0.9)
    assert result.value == 1.0

    result = correlation_bounds(df, max_correlation=0.5)
    assert result.value == 0.0

    df_neg = pl.LazyFrame(
        {
            "a": [1, 2, 3],
            "b": [3, 2, 1],  # -1.0
        }
    )
    result = correlation_bounds(df_neg, min_correlation=0.0)
    assert result.value == 0.0


# --- Entropy Tests ---


def test_column_entropy_uniform():
    """Uniform distribution has high entropy."""
    df = pl.LazyFrame({"x": ["a", "b", "c", "d"]})
    result = column_entropy(df)
    # log(4) = 1.386...
    assert result.value is not None
    assert result.value > 1.3


def test_column_entropy_all_same():
    """All same values has zero entropy."""
    df = pl.LazyFrame({"x": ["a", "a", "a", "a"]})
    result = column_entropy(df)
    assert result.value == 0.0


def test_column_entropy_normalized():
    """Normalized entropy should be in [0, 1]."""
    df = pl.LazyFrame({"x": ["a", "b", "c", "d"]})
    result = column_entropy(df, normalize=True)
    assert result.value is not None
    assert 0.99 <= result.value <= 1.0  # Uniform = max entropy = 1.0


def test_column_entropy_empty():
    """Empty/all-null column has zero entropy."""
    df = pl.LazyFrame({"x": pl.Series([], dtype=pl.Utf8)})
    result = column_entropy(df)
    assert result.value == 0.0


# --- Skewness Tests ---


def test_column_skewness_symmetric():
    """Symmetric distribution has skewness near zero."""
    df = pl.LazyFrame({"x": [1.0, 2.0, 3.0, 4.0, 5.0]})
    result = column_skewness(df)
    assert result.value is not None
    assert abs(result.value) < 0.01


def test_column_skewness_right_skewed():
    """Right-skewed distribution has positive skewness."""
    df = pl.LazyFrame({"x": [1.0, 1.0, 1.0, 1.0, 10.0]})
    result = column_skewness(df)
    assert result.value is not None
    assert result.value > 1.0  # Positively skewed


def test_column_skewness_left_skewed():
    """Left-skewed distribution has negative skewness."""
    df = pl.LazyFrame({"x": [10.0, 10.0, 10.0, 10.0, 1.0]})
    result = column_skewness(df)
    assert result.value is not None
    assert result.value < -1.0  # Negatively skewed


def test_column_skewness_non_numeric():
    """Non-numeric column returns error."""
    df = pl.LazyFrame({"x": ["a", "b", "c"]})
    result = column_skewness(df)
    assert result.value is None
    assert result.error is not None


# --- Kurtosis Tests ---


def test_column_kurtosis_uniform():
    """Uniform distribution has negative excess kurtosis."""
    df = pl.LazyFrame({"x": list(range(100))})
    result = column_kurtosis(df)
    assert result.value is not None
    # Uniform has kurtosis ~ -1.2
    assert result.value < 0


def test_column_kurtosis_peaky():
    """Distribution with heavy center has positive kurtosis."""
    # Create a leptokurtic distribution (heavy tails + peak)
    import random

    random.seed(42)
    values = [0.0] * 100 + [10.0, -10.0]  # Mostly center with outliers
    df = pl.LazyFrame({"x": values})
    result = column_kurtosis(df)
    assert result.value is not None
    assert result.value > 0  # Positive excess kurtosis


def test_column_kurtosis_pearsons():
    """Test Pearson's kurtosis (normal = 3)."""
    df = pl.LazyFrame({"x": list(range(100))})
    result = column_kurtosis(df, excess=False)
    assert result.value is not None
    # Pearson's = excess + 3
    assert result.value > 1.5  # Should be around 1.8 (excess -1.2 + 3)


def test_column_kurtosis_non_numeric():
    """Non-numeric column returns error."""
    df = pl.LazyFrame({"x": ["a", "b", "c"]})
    result = column_kurtosis(df)
    assert result.value is None
    assert result.error is not None


class TestPopulationStabilityIndex:
    """It had no tests at all, and neither did `ks_test` - 190 lines of the
    file were unexercised."""

    def _psi(self, actual, expected):
        from heldtospec.metrics.stats import PopulationStabilityIndex

        frame = pl.LazyFrame({"a": actual, "b": expected})
        return PopulationStabilityIndex()(frame, actual="a", expected="b")

    def test_identical_distributions_score_zero(self):
        assert self._psi(list(range(100)), list(range(100))).value == 0.0

    def test_a_shifted_distribution_scores_above_the_significant_band(self):
        """The docstring's bands: >0.25 is a significant shift."""
        result = self._psi(list(range(100)), [x + 50 for x in range(100)])
        assert result.value > 0.25

    def test_a_categorical_shift_is_measured(self):
        result = self._psi(["x"] * 60 + ["y"] * 40, ["x"] * 40 + ["y"] * 60)
        assert result.value == pytest.approx(0.1622, abs=1e-3)
        assert result.details["is_numeric"] is False

    def test_lower_is_better_so_a_max_rule_fires(self):
        from heldtospec.config import ThresholdRule
        from heldtospec.validation.thresholds import check_thresholds

        value = self._psi(list(range(100)), [x + 50 for x in range(100)]).value
        violations = check_thresholds(
            [{"metric": "population_stability_index", "value": value}],
            {"population_stability_index": ThresholdRule(max=0.25)},
            {},
        )
        assert len(violations) == 1

    def test_identical_data_does_not_fire(self):
        """The case that must stay quiet."""
        from heldtospec.config import ThresholdRule
        from heldtospec.validation.thresholds import check_thresholds

        value = self._psi(list(range(100)), list(range(100))).value
        assert not check_thresholds(
            [{"metric": "population_stability_index", "value": value}],
            {"population_stability_index": ThresholdRule(max=0.25)},
            {},
        )

    def test_a_numeric_column_against_a_string_one_is_an_error(self):
        """It fell through to the categorical branch and compared the values as
        opaque keys - every key belonging to one side only - which returned
        15.64 with no error: a large, confident number meaning nothing."""
        result = self._psi([1.0, 2.0, 3.0, 4.0], ["a", "b", "c", "d"])
        assert result.value is None
        assert "different kinds" in result.error
        assert "Float64" in result.error and "String" in result.error

    def test_the_reverse_mixture_is_also_an_error(self):
        result = self._psi(["a", "b", "c", "d"], [1.0, 2.0, 3.0, 4.0])
        assert result.value is None
        assert "different kinds" in result.error

    def test_a_missing_column_is_named(self):
        from heldtospec.metrics.stats import PopulationStabilityIndex

        frame = pl.LazyFrame({"a": [1.0, 2.0]})
        result = PopulationStabilityIndex()(frame, actual="a", expected="nope")
        assert result.value is None
        assert "not found" in result.error

    def test_an_empty_series_is_an_error_not_a_zero(self):
        result = self._psi([None, None], [1.0, 2.0])
        assert result.value is None
        assert "empty" in result.error


class TestKSTest:
    """SciPy appeared in no dependency list at all, so this registered metric
    was advertised by `--list-metrics` and `docs/METRICS.md` and could never
    run in a default install."""

    def _frame(self):
        return pl.LazyFrame({"a": [1.0, 2.0, 3.0], "b": [4.0, 5.0, 6.0]})

    def test_the_error_names_the_extra_to_install(self):
        import builtins

        from heldtospec.metrics.stats import KSTest

        real_import = builtins.__import__

        def import_without_scipy(name, *args, **kwargs):
            if name == "scipy":
                raise ImportError("scipy intentionally hidden")
            return real_import(name, *args, **kwargs)

        with pytest.MonkeyPatch.context() as monkeypatch:
            monkeypatch.setattr(builtins, "__import__", import_without_scipy)
            result = KSTest()(self._frame(), actual="a", expected="b")
        assert result.value is None
        assert "heldtospec[stats]" in result.error

    def test_an_all_null_column_is_named_rather_than_reaching_scipy(self):
        """The guard checked `len(data)` - the frame before nulls were dropped
        - so an all-null column passed it and failed inside scipy with a
        message about empty input rather than about the column."""
        import sys
        import types

        from heldtospec.metrics.stats import KSTest

        class _Result:
            statistic, pvalue = 0.5, 0.1

        def _ks_2samp(left, right):
            if len(left) == 0 or len(right) == 0:
                raise AssertionError("reached scipy with an empty sample")
            return _Result()

        scipy = types.ModuleType("scipy")
        stats_module = types.ModuleType("scipy.stats")
        stats_module.ks_2samp = _ks_2samp
        scipy.stats = stats_module
        saved = {k: sys.modules.get(k) for k in ("scipy", "scipy.stats")}
        sys.modules["scipy"], sys.modules["scipy.stats"] = scipy, stats_module
        try:
            frame = pl.LazyFrame(
                {"a": [None, None], "b": [1.0, 2.0]},
                schema={"a": pl.Float64, "b": pl.Float64},
            )
            result = KSTest()(frame, actual="a", expected="b")
            assert result.value is None
            assert "No non-null values" in result.error
            assert "'a'" in result.error

            # ...and the normal path still reaches the statistic.
            ok = KSTest()(self._frame(), actual="a", expected="b")
            assert ok.value == 0.5
            assert ok.details["p_value"] == 0.1
        finally:
            for name, module in saved.items():
                if module is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = module

    def test_a_zero_row_frame_is_still_reported(self):
        from heldtospec.metrics.stats import KSTest

        frame = pl.LazyFrame(
            {"a": [], "b": []}, schema={"a": pl.Float64, "b": pl.Float64}
        )
        result = KSTest()(frame, actual="a", expected="b")
        assert result.value is None
        assert result.error


class TestTheTwoDriftMetricsAnswerTheSameQuestionDifferently:
    def test_their_scales_differ_and_both_docstrings_say_so(self):
        import inspect

        from heldtospec.metrics.stats import KSTest, PopulationStabilityIndex

        psi_doc = inspect.getdoc(PopulationStabilityIndex)
        ks_doc = inspect.getdoc(KSTest)
        assert "unbounded above" in psi_doc
        assert "0.0 to 1.0" in ks_doc
        # Each points at the other, so neither is read in isolation.
        assert "ks_test" in psi_doc
        assert "population_stability_index" in ks_doc

    def test_both_are_max_rules(self):
        import inspect

        from heldtospec.metrics.stats import KSTest, PopulationStabilityIndex

        assert "``max:``" in inspect.getdoc(PopulationStabilityIndex)
        assert "``max:``" in inspect.getdoc(KSTest)
