"""Tests for the pearson_r metric used by the predictor_target_correlation scope."""

import polars as pl
import pytest

from heldtospec.metrics.correlation import pearson_r


def _xy(x_cols: dict, y_vals: list, y_name: str = "target"):
    return pl.DataFrame(x_cols).lazy(), pl.Series(y_name, y_vals)


def test_perfect_positive_correlation():
    X, y = _xy({"a": [1.0, 2.0, 3.0, 4.0]}, [2.0, 4.0, 6.0, 8.0])
    result = pearson_r(X, y)
    assert result.error is None
    assert abs(result.value - 1.0) < 1e-9


def test_perfect_negative_correlation_reports_magnitude_and_keeps_the_sign():
    """Was `assert abs(result.value + 1.0) < 1e-9` - "single predictor should
    report signed r". Accurate about the intent, and the intent made the value
    mean two different things depending on how many other columns were in the
    frame. The sign is kept, in `details`."""
    X, y = _xy({"a": [1.0, 2.0, 3.0, 4.0]}, [8.0, 6.0, 4.0, 2.0])
    result = pearson_r(X, y)
    assert abs(result.value - 1.0) < 1e-9
    assert abs(result.details["strongest_r"] + 1.0) < 1e-9


def test_multiple_predictors_report_strongest_magnitude():
    X, y = _xy(
        {"weak": [1.0, 5.0, 2.0, 9.0], "strong": [1.0, 2.0, 3.0, 4.0]},
        [2.0, 4.0, 6.0, 8.0],
    )
    result = pearson_r(X, y)
    assert result.details["strongest_predictor"] == "strong"
    assert result.value > 0.99
    assert set(result.details["correlations"]) == {"weak", "strong"}


def test_zero_variance_predictor_is_undefined_not_zero():
    X, y = _xy({"flat": [3.0, 3.0, 3.0, 3.0]}, [1.0, 2.0, 3.0, 4.0])
    result = pearson_r(X, y)
    # No usable correlation at all -> surfaced as an error, not a bogus 0.0
    assert result.value is None
    assert result.details["correlations"]["flat"] is None


def test_non_numeric_predictor_reported_as_none():
    X, y = _xy({"txt": ["a", "b", "c", "d"]}, [1.0, 2.0, 3.0, 4.0])
    result = pearson_r(X, y)
    assert result.details["correlations"]["txt"] is None


def test_length_mismatch_is_an_error():
    X = pl.DataFrame({"a": [1.0, 2.0, 3.0]}).lazy()
    y = pl.Series("target", [1.0, 2.0])
    result = pearson_r(X, y)
    assert result.value is None
    assert "does not match" in result.error


def test_too_few_rows_is_an_error():
    X, y = _xy({"a": [1.0]}, [2.0])
    result = pearson_r(X, y)
    assert result.value is None
    assert "2 rows" in result.error


def test_min_abs_correlation_gate_fails_weak_relationship():
    X, y = _xy({"a": [1.0, 2.0, 3.0, 4.0]}, [5.0, 3.0, 4.0, 3.2])
    result = pearson_r(X, y, min_abs_correlation=0.95)
    assert result.error is not None
    assert "min_abs_correlation" in result.details


def test_min_abs_correlation_gate_passes_strong_relationship():
    X, y = _xy({"a": [1.0, 2.0, 3.0, 4.0]}, [2.0, 4.0, 6.0, 8.0])
    result = pearson_r(X, y, min_abs_correlation=0.95)
    assert result.error is None


def test_registered_in_metric_registry():
    from heldtospec.metric_loader import discover_and_load_all_metrics
    from heldtospec.registry import get_metric_metadata

    discover_and_load_all_metrics()
    meta = get_metric_metadata("pearson_r")
    assert meta is not None


class TestTheValueDoesNotDependOnTheShapeOfTheFrame:
    """`value` was signed when exactly one predictor had a *defined*
    correlation and absolute otherwise, so the same column with the same
    correlation produced opposite verdicts::

        predictor 'a' correlates -1.0 with the target
          a alone                     -> value -1.0   `min: 0.5` FAILS
          a plus an unrelated column  -> value  1.0   `min: 0.5` PASSES

    And "usable" counts *defined* correlations, so a second column being
    constant or non-numeric flipped it back again - the verdict turned on
    whether some other column happened to vary.
    """

    Y = [1.0, 2.0, 3.0, 4.0, 5.0]
    A = [5.0, 4.0, 3.0, 2.0, 1.0]  # r = -1.0 with Y

    def _value(self, extra=None):
        columns = {"a": self.A}
        if extra:
            columns.update(extra)
        result = pearson_r(*_xy(columns, self.Y))
        return result.value, result.details

    def test_one_predictor(self):
        assert self._value()[0] == pytest.approx(1.0)

    def test_plus_an_unrelated_numeric_column(self):
        assert self._value({"b": [1.0, 9.0, 2.0, 8.0, 3.0]})[0] == pytest.approx(1.0)

    def test_plus_a_constant_column_whose_correlation_is_undefined(self):
        assert self._value({"c": [7.0] * 5})[0] == pytest.approx(1.0)

    def test_plus_a_non_numeric_column(self):
        assert self._value({"t": list("vwxyz")})[0] == pytest.approx(1.0)

    def test_every_shape_gives_the_same_value(self):
        """The property, stated directly."""
        values = [
            self._value()[0],
            self._value({"b": [1.0, 9.0, 2.0, 8.0, 3.0]})[0],
            self._value({"c": [7.0] * 5})[0],
            self._value({"t": list("vwxyz")})[0],
        ]
        assert len(set(values)) == 1, values

    def test_the_sign_is_still_available(self):
        for extra in (None, {"b": [1.0, 9.0, 2.0, 8.0, 3.0]}, {"c": [7.0] * 5}):
            _, details = self._value(extra)
            assert details["strongest_r"] == pytest.approx(-1.0)
            assert details["correlations"]["a"] == pytest.approx(-1.0)

    def test_a_min_rule_now_behaves_the_same_either_way(self):
        from heldtospec.config import ThresholdRule
        from heldtospec.validation.thresholds import check_thresholds

        for extra in (None, {"b": [1.0, 9.0, 2.0, 8.0, 3.0]}):
            value, _ = self._value(extra)
            violations = check_thresholds(
                [{"metric": "pearson_r", "value": value}],
                {"pearson_r": ThresholdRule(min=0.5)},
                {},
            )
            assert violations == [], f"extra={extra} produced {violations}"

    def test_the_value_is_always_within_zero_and_one(self):
        for extra in (None, {"b": [1.0, 9.0, 2.0, 8.0, 3.0]}, {"t": list("vwxyz")}):
            value, _ = self._value(extra)
            assert 0.0 <= value <= 1.0


class TestDetailsAlwaysCarryCorrelations:
    """The docstring says `details['correlations']` always carries the
    per-predictor coefficients, so a consumer can index it without a guard.
    Three early returns gave `details={}`."""

    def test_no_predictor_columns(self):
        result = pearson_r(pl.DataFrame({}).lazy(), pl.Series("t", [1.0, 2.0]))
        assert result.details["correlations"] == {}
        assert "No predictor columns" in result.error

    def test_row_count_mismatch(self):
        result = pearson_r(
            pl.DataFrame({"a": [1.0, 2.0]}).lazy(), pl.Series("t", [1.0, 2.0, 3.0])
        )
        assert result.details["correlations"] == {}
        assert "does not match" in result.error

    def test_fewer_than_two_rows(self):
        result = pearson_r(pl.DataFrame({"a": [1.0]}).lazy(), pl.Series("t", [1.0]))
        assert result.details["correlations"] == {}
        assert "2 rows" in result.error

    def test_the_normal_path_still_carries_them(self):
        result = pearson_r(*_xy({"a": [1.0, 2.0, 3.0]}, [2.0, 4.0, 6.0]))
        assert result.details["correlations"]["a"] == pytest.approx(1.0)
