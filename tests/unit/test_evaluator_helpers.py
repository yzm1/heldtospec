# tests/unit/test_evaluator_helpers.py
import logging

import polars as pl
import pytest

from heldtospec.config import AnalysisTask, ColumnMetricRule, ThresholdRule
from heldtospec.errors import ExitCode
from heldtospec.evaluator import (
    _evaluate_iterative_column_metrics,
    _evaluate_predictor_target,
    _evaluate_slice_aggregate,
    _metrics_for_col,
    _serialize_metric_value,
    run_analysis_task,
)
from heldtospec.execution.runner import execute_metric
from heldtospec.log import logger as heldtospec_logger  # Import the logger instance
from heldtospec.validation.thresholds import (
    _coerce_numeric_value,
    check_thresholds,
)


@pytest.fixture
def sample_rules_for_evaluator() -> list[ColumnMetricRule]:  # Added type hint
    return [
        ColumnMetricRule(cols=["exact_match", "another"], metrics=["metric_A"]),
        ColumnMetricRule(cols=["^prefix_.*$"], metrics=["metric_B", "metric_C"]),
        ColumnMetricRule(cols=[".*_suffix$"], metrics=["metric_D"]),
        ColumnMetricRule(
            cols=[".*malformed[.*"], metrics=["metric_E"]
        ),  # Malformed regex
    ]


@pytest.fixture
def default_metrics_for_evaluator() -> list[str]:  # Added type hint
    return ["default_metric"]


def test_metrics_for_col_exact_match(
    sample_rules_for_evaluator: list[ColumnMetricRule],
    default_metrics_for_evaluator: list[str],
):
    assert _metrics_for_col(
        "exact_match", sample_rules_for_evaluator, default_metrics_for_evaluator
    ) == [("metric_A", {})]


def test_metrics_for_col_regex_match(
    sample_rules_for_evaluator: list[ColumnMetricRule],
    default_metrics_for_evaluator: list[str],
):
    assert _metrics_for_col(
        "prefix_test", sample_rules_for_evaluator, default_metrics_for_evaluator
    ) == [("metric_B", {}), ("metric_C", {})]
    assert _metrics_for_col(
        "anything_suffix", sample_rules_for_evaluator, default_metrics_for_evaluator
    ) == [("metric_D", {})]


def test_metrics_for_col_no_match(
    sample_rules_for_evaluator: list[ColumnMetricRule],
    default_metrics_for_evaluator: list[str],
):
    assert _metrics_for_col(
        "no_match_here", sample_rules_for_evaluator, default_metrics_for_evaluator
    ) == [("default_metric", {})]


def test_metrics_for_col_first_match_wins(
    default_metrics_for_evaluator: list[str],
):  # Removed sample_rules
    rules = [
        ColumnMetricRule(cols=["specific"], metrics=["m_specific"]),
        ColumnMetricRule(
            cols=["specific", "general"], metrics=["m_general"]
        ),  # This rule won't be hit for "specific"
    ]
    assert _metrics_for_col("specific", rules, default_metrics_for_evaluator) == [
        ("m_specific", {})
    ]


def test_metrics_for_col_malformed_regex(
    sample_rules_for_evaluator: list[ColumnMetricRule],
    default_metrics_for_evaluator: list[str],
    caplog,
):
    # Test that a malformed regex in a rule is skipped and doesn't break processing.
    # The function should log an error and proceed (e.g., fall back to default or next rule).
    with caplog.at_level(
        logging.ERROR, logger=heldtospec_logger.name
    ):  # Use the imported logger instance's name
        # This column name would match the malformed regex if it were valid
        result = _metrics_for_col(
            "col_with_malformed[text]",
            sample_rules_for_evaluator,
            default_metrics_for_evaluator,
        )
        # Since the malformed rule is skipped, it should fall back to default metrics.
        assert result == [("default_metric", {})]

    assert any(
        "Invalid regex pattern" in record.message and ".*malformed[.*" in record.message
        for record in caplog.records
        if record.levelname == "ERROR"
    ), "Expected error log for malformed regex not found."


# --- Tests for _coerce_numeric_value ---


def test_coerce_numeric_value_none():
    assert _coerce_numeric_value(None) is None


def test_coerce_numeric_value_error_string():
    assert _coerce_numeric_value("ERROR: some error") is None


def test_coerce_numeric_value_json_serialized_number():
    assert _coerce_numeric_value("42") == 42.0
    assert _coerce_numeric_value("3.14") == 3.14


def test_coerce_numeric_value_json_serialized_complex():
    # JSON-serialized number should parse correctly
    assert _coerce_numeric_value("123") == 123.0
    # JSON-serialized string that's not a number should return None
    assert _coerce_numeric_value('"not a number"') is None


def test_coerce_numeric_value_boolean():
    """ASSERTED THE DEFECT: this pinned bools to None with no rationale, and
    the consequence was that no boolean metric could be gated. `volume_anomaly`
    would detect the anomaly, return True, and `thresholds: {max: 0}` produced
    no violation - the run exited 0. A boolean is the natural way to write "did
    this go wrong", and `max: 0` the natural gate for it."""
    assert _coerce_numeric_value(True) == 1.0
    assert _coerce_numeric_value(False) == 0.0
    # The guard that matters is still there: the *string* "True" is not a number.
    assert _coerce_numeric_value("True") is None


def test_coerce_numeric_value_int_float():
    assert _coerce_numeric_value(42) == 42.0
    assert _coerce_numeric_value(3.14) == 3.14


def test_coerce_numeric_value_invalid_string():
    assert _coerce_numeric_value("not a number") is None


def test_coerce_numeric_value_complex_types():
    assert _coerce_numeric_value({"key": "value"}) is None
    assert _coerce_numeric_value([1, 2, 3]) is None


# --- Tests for check_thresholds ---


def test_check_thresholds_min_violation():
    results = [{"metric": "test_metric", "column": "col1", "value": 5.0}]
    thresholds = {"test_metric": ThresholdRule(min=10.0)}
    violations = check_thresholds(results, thresholds, {})

    assert len(violations) == 1
    assert violations[0].metric == "test_metric"
    assert violations[0].column == "col1"
    assert violations[0].value == 5.0
    assert violations[0].threshold_type == "min"
    assert violations[0].threshold == 10.0


def test_check_thresholds_max_violation():
    results = [{"metric": "test_metric", "column": "col1", "value": 15.0}]
    thresholds = {"test_metric": ThresholdRule(max=10.0)}
    violations = check_thresholds(results, thresholds, {})

    assert len(violations) == 1
    assert violations[0].metric == "test_metric"
    assert violations[0].column == "col1"
    assert violations[0].value == 15.0
    assert violations[0].threshold_type == "max"
    assert violations[0].threshold == 10.0


def test_check_thresholds_column_specific():
    results = [{"metric": "test_metric", "column": "special_col", "value": 5.0}]
    thresholds = {"test_metric": ThresholdRule(min=1.0)}
    column_thresholds = {"special_col": {"test_metric": ThresholdRule(min=10.0)}}
    violations = check_thresholds(results, thresholds, column_thresholds)

    # Column-specific threshold should override global
    assert len(violations) == 1
    assert violations[0].threshold == 10.0


def test_check_thresholds_no_violations():
    results = [{"metric": "test_metric", "column": "col1", "value": 5.0}]
    thresholds = {"test_metric": ThresholdRule(min=1.0, max=10.0)}
    violations = check_thresholds(results, thresholds, {})

    assert len(violations) == 0


def test_check_thresholds_skips_invalid_rows():
    results = [
        {"metric": 123, "column": "col1", "value": 5.0},  # Invalid metric name
        {
            "metric": "test_metric",
            "column": "col1",
            "value": "ERROR: failed",
        },  # Non-numeric value
        {},  # Missing metric
    ]
    thresholds = {"test_metric": ThresholdRule(min=10.0)}
    violations = check_thresholds(results, thresholds, {})

    assert len(violations) == 0


def test_check_thresholds_eq_violation():
    metrics = [{"metric": "count", "column": "all", "value": 100}]
    rules = {"count": ThresholdRule(eq=50)}
    violations = check_thresholds(metrics, rules, {})
    assert len(violations) == 1
    assert violations[0].threshold_type == "eq"
    assert violations[0].threshold == 50
    assert violations[0].value == 100


def test_check_thresholds_eq_no_violation():
    metrics = [{"metric": "count", "column": "all", "value": 50}]
    rules = {"count": ThresholdRule(eq=50)}
    violations = check_thresholds(metrics, rules, {})
    assert len(violations) == 0


def test_check_thresholds_eq_with_float():
    metrics = [{"metric": "ratio", "column": "all", "value": 0.75}]
    rules = {"ratio": ThresholdRule(eq=0.5)}
    violations = check_thresholds(metrics, rules, {})
    assert len(violations) == 1
    assert violations[0].threshold_type == "eq"
    assert violations[0].threshold == 0.5
    assert violations[0].value == 0.75


def test_check_thresholds_eq_combined_with_min_max():
    # Test that eq can be used alongside min/max in the same rule
    metrics = [{"metric": "value", "column": "all", "value": 50}]
    rules = {"value": ThresholdRule(min=0, max=100, eq=50)}
    violations = check_thresholds(metrics, rules, {})
    # Should pass eq, min, and max checks
    assert len(violations) == 0


# --- Tests for _serialize_metric_value ---


def test_serialize_metric_value_dict():
    value = {"key": "value", "nested": {"x": 1}}
    result = _serialize_metric_value("test_metric", "test_task", value)
    assert result == '{"key": "value", "nested": {"x": 1}}'


def test_serialize_metric_value_list():
    value = [1, 2, 3, "four"]
    result = _serialize_metric_value("test_metric", "test_task", value)
    assert result == '[1, 2, 3, "four"]'


def test_serialize_metric_value_scalars():
    assert _serialize_metric_value("m", "t", "string") == "string"
    assert _serialize_metric_value("m", "t", 42) == 42
    assert _serialize_metric_value("m", "t", 3.14) == 3.14
    assert _serialize_metric_value("m", "t", True) is True
    assert _serialize_metric_value("m", "t", None) is None


def test_serialize_metric_value_non_json_serializable_dict(caplog):
    # Create a dict with non-serializable content
    class NonSerializable:
        pass

    value = {"key": NonSerializable()}
    with caplog.at_level(logging.ERROR, logger=heldtospec_logger.name):
        result = _serialize_metric_value("test_metric", "test_task", value)

    # Should fall back to str() representation
    assert isinstance(result, str)
    assert "NonSerializable" in result


def test_serialize_metric_value_unusual_type(caplog):
    class CustomType:
        def __str__(self):
            return "custom_representation"

    value = CustomType()
    with caplog.at_level(logging.WARNING, logger=heldtospec_logger.name):
        result = _serialize_metric_value("test_metric", "test_task", value)

    assert result == "custom_representation"
    assert any("unusual non-scalar" in record.message for record in caplog.records)


# --- Tests for execute_metric ---


def testexecute_metric_success():
    def simple_metric(lf):
        return 42

    lf = pl.LazyFrame({"a": [1, 2, 3]})
    result, duration_ms = execute_metric(
        "simple_metric", simple_metric, lf, {}, "test_task"
    )
    assert result.value == 42
    assert duration_ms >= 0  # Timing should be non-negative


def testexecute_metric_with_parameters():
    def metric_with_params(lf, multiplier=1):
        return 10 * multiplier

    lf = pl.LazyFrame({"a": [1, 2, 3]})
    result, duration_ms = execute_metric(
        "metric_with_params", metric_with_params, lf, {"multiplier": 5}, "test_task"
    )
    assert result.value == 50
    assert duration_ms >= 0


def testexecute_metric_rejects_a_parameter_the_metric_cannot_accept(caplog):
    """This test used to assert the opposite.

    It configured `{"param": "value"}` for a metric that takes none and
    asserted the result was 100 - the value produced by silently retrying with
    no parameters at all. That fallback is what let a mistyped parameter name
    return a confident wrong number: for a metric whose parameters are all
    optional, the retry succeeded and computed with the defaults, so the user
    asked for `factor: 10.0`, got the answer for `factor: 1.0`, and nothing in
    the result said so.
    """

    def old_metric(lf):
        return 100

    lf = pl.LazyFrame({"a": [1, 2, 3]})
    with caplog.at_level(logging.ERROR, logger=heldtospec_logger.name):
        result, duration_ms = execute_metric(
            "old_metric", old_metric, lf, {"param": "value"}, "test_task"
        )

    assert result.value is None
    assert "'param'" in result.error
    assert duration_ms >= 0


def testexecute_metric_runs_a_no_parameter_metric_bare(caplog):
    """The other half: no parameters configured, so nothing to reject."""

    def old_metric(lf):
        return 100

    lf = pl.LazyFrame({"a": [1, 2, 3]})
    result, duration_ms = execute_metric("old_metric", old_metric, lf, {}, "test_task")

    assert result.value == 100
    assert result.error is None
    assert duration_ms >= 0


def testexecute_metric_typeerror_retry_fails(caplog):
    """A TypeError raised *inside* the metric must still surface as one.

    This passed a bogus `{"param": "value"}` that the metric could not accept,
    so with the pre-flight parameter check it never reached the metric body at
    all - the fixture masked the very thing the test is named for. It now calls
    the metric cleanly, so the internal TypeError is what is being tested.
    """

    def broken_metric(lf):
        raise TypeError("Something fundamentally wrong")

    lf = pl.LazyFrame({"a": [1, 2, 3]})
    with caplog.at_level(logging.ERROR, logger=heldtospec_logger.name):
        result, duration_ms = execute_metric(
            "broken_metric", broken_metric, lf, {}, "test_task"
        )

    assert result.error is not None
    assert "TypeError" in result.error
    assert duration_ms >= 0


def testexecute_metric_unexpected_exception(caplog):
    def failing_metric(lf):
        raise ValueError("Unexpected failure")

    lf = pl.LazyFrame({"a": [1, 2, 3]})
    with caplog.at_level(logging.ERROR, logger=heldtospec_logger.name):
        result, duration_ms = execute_metric(
            "failing_metric", failing_metric, lf, {}, "test_task"
        )

    assert result.error is not None
    assert "ValueError" in result.error
    assert duration_ms >= 0


def testexecute_metric_predictor_target():
    def correlation_metric(X, y):
        return 0.85

    X = pl.LazyFrame({"feature": [1, 2, 3]})
    y = pl.Series("target", [10, 20, 30])
    result, duration_ms = execute_metric(
        "correlation_metric",
        correlation_metric,
        (X, y),
        {},
        "test_task",
        is_predictor_target_metric=True,
    )
    assert result.value == 0.85
    assert duration_ms >= 0


# --- Tests for _evaluate_slice_aggregate ---


def test_evaluate_slice_aggregate_no_default_metrics(caplog):
    task = AnalysisTask(
        name="test_task",
        data_source_name="test_source",
        scope="slice_aggregate",
        default_metrics=[],
    )
    lf = pl.LazyFrame({"a": [1, 2, 3]})

    with caplog.at_level(logging.WARNING, logger=heldtospec_logger.name):
        results = _evaluate_slice_aggregate(lf, task, {})

    assert len(results) == 0
    assert any(
        "No default_metrics defined" in record.message for record in caplog.records
    )


# --- Tests for _evaluate_iterative_column_metrics ---


def test_evaluate_iterative_column_metrics_no_columns(caplog):
    task = AnalysisTask(
        name="test_task",
        data_source_name="test_source",
        scope="column_global",
        default_metrics=["test_metric"],
    )
    lf = pl.LazyFrame()  # Empty DataFrame

    with caplog.at_level(logging.WARNING, logger=heldtospec_logger.name):
        results = _evaluate_iterative_column_metrics(lf, task, {})

    assert len(results) == 0
    assert any("Slice has no columns" in record.message for record in caplog.records)


# --- Tests for _evaluate_predictor_target ---


def test_evaluate_predictor_target_no_default_metrics(caplog):
    task = AnalysisTask(
        name="test_task",
        data_source_name="test_source",
        scope="predictor_target_correlation",
        default_metrics=[],
    )
    X = pl.LazyFrame({"feature": [1, 2, 3]})
    y = pl.Series("target", [10, 20, 30])

    with caplog.at_level(logging.WARNING, logger=heldtospec_logger.name):
        results = _evaluate_predictor_target((X, y), task, {"target_column": "target"})

    assert len(results) == 0
    assert any("No default_metrics" in record.message for record in caplog.records)


# --- Tests for run_analysis_task ---


def test_run_analysis_task_empty_lazyframe(caplog, registry_cleanup):
    """Test that empty LazyFrame slices are skipped."""
    from heldtospec.registry import register

    @register
    def test_metric_for_empty(lf):
        return 42

    task = AnalysisTask(
        name="test_task",
        data_source_name="test_source",
        scope="slice_aggregate",
        default_metrics=["test_metric_for_empty"],
    )

    # Create empty LazyFrame
    empty_lf = pl.LazyFrame()

    def iterator():
        yield empty_lf, {"slice_id": 1}

    with caplog.at_level(logging.WARNING, logger=heldtospec_logger.name):
        results, exit_code, _ = run_analysis_task(task, empty_lf, iterator())

    assert [result["metric"] for result in results] == ["EVALUATOR_SETUP_ERROR"]
    assert exit_code == ExitCode.METRIC_ERROR
    assert any(
        "Skipping empty data slice" in record.message for record in caplog.records
    )


def test_run_analysis_task_empty_predictor_target(caplog, registry_cleanup):
    """Test that empty predictor-target tuples are skipped."""
    from heldtospec.registry import register

    @register
    def test_correlation_metric(X, y):
        return 0.5

    task = AnalysisTask(
        name="test_task",
        data_source_name="test_source",
        scope="predictor_target_correlation",
        default_metrics=["test_correlation_metric"],
    )

    # Empty X and y
    empty_X = pl.LazyFrame()
    empty_y = pl.Series("target", [], dtype=pl.Float64)

    def iterator():
        yield (empty_X, empty_y), {"target_column": "target"}

    with caplog.at_level(logging.WARNING, logger=heldtospec_logger.name):
        results, exit_code, _ = run_analysis_task(task, empty_X, iterator())

    assert [result["metric"] for result in results] == ["EVALUATOR_SETUP_ERROR"]
    assert exit_code == ExitCode.METRIC_ERROR
    assert any(
        "Skipping empty data slice" in record.message for record in caplog.records
    )


def test_run_analysis_task_empty_predictor_target_modern_scope(
    caplog, registry_cleanup
):
    task = AnalysisTask(
        name="test_task",
        data_source_name="test_source",
        scope="correlation",
        default_metrics=["unused_metric"],
    )
    empty_x = pl.LazyFrame(schema={"feature": pl.Int64})
    empty_y = pl.Series("target", [], dtype=pl.Float64)

    with caplog.at_level(logging.WARNING, logger=heldtospec_logger.name):
        results, exit_code, _ = run_analysis_task(
            task,
            empty_x,
            iter([((empty_x, empty_y), {"target_column": "target"})]),
        )

    assert [result["metric"] for result in results] == ["EVALUATOR_SETUP_ERROR"]
    assert exit_code == ExitCode.METRIC_ERROR
    assert any(
        "Skipping empty data slice" in record.message for record in caplog.records
    )


def test_metric_error_takes_precedence_over_threshold_violation(registry_cleanup):
    from heldtospec.registry import register

    @register
    def codex_success(df):
        return 1

    @register
    def codex_failure(df):
        raise RuntimeError("boom")

    task = AnalysisTask(
        name="test_task",
        dataset="test_source",
        scope="table",
        checks=["codex_success", "codex_failure"],
        thresholds={"codex_success": ThresholdRule(min=2)},
    )
    lf = pl.DataFrame({"value": [1]}).lazy()
    results, exit_code, violations = run_analysis_task(task, lf, iter([(lf, {})]))

    assert len(results) == 2
    assert violations
    assert exit_code == ExitCode.METRIC_ERROR


def test_run_analysis_task_unknown_strategy(caplog, registry_cleanup):
    """Test that unknown strategies generate EVALUATOR_SETUP_ERROR."""
    from heldtospec.registry import register

    @register
    def test_metric_unknown(lf):
        return 42

    task = AnalysisTask.model_construct(
        name="test_task",
        data_source_name="test_source",
        scope="unknown_strategy",
        default_metrics=["test_metric_unknown"],
    )

    lf = pl.LazyFrame({"a": [1, 2, 3]})

    def iterator():
        yield lf, {"slice_id": 1}

    with caplog.at_level(logging.ERROR, logger=heldtospec_logger.name):
        results, exit_code, _ = run_analysis_task(task, lf, iterator())

    assert len(results) == 1
    assert exit_code == ExitCode.METRIC_ERROR
    assert results[0]["metric"] == "EVALUATOR_SETUP_ERROR"
    assert "unknown_strategy" in results[0]["value"]
    assert any("No evaluation handler" in record.message for record in caplog.records)


def test_run_analysis_task_slice_evaluation_exception(caplog, registry_cleanup):
    """Test that exceptions during slice evaluation are caught."""
    import unittest.mock
    from unittest.mock import patch

    from heldtospec.registry import register

    @register
    def test_metric_exception(lf):
        return 42

    task = AnalysisTask(
        name="test_task",
        data_source_name="test_source",
        scope="table",
        default_metrics=["test_metric_exception"],
    )

    lf = pl.LazyFrame({"a": [1, 2, 3]})

    def iterator():
        yield lf, {"slice_id": 1}

    # Mock EVALUATION_HANDLERS to use a mock function that raises exception
    with patch.dict("heldtospec.evaluator.EVALUATION_HANDLERS") as mock_handlers:
        mock_eval = unittest.mock.Mock(
            side_effect=RuntimeError("Slice evaluation failed")
        )
        mock_handlers["table"] = mock_eval

        with caplog.at_level(logging.ERROR, logger=heldtospec_logger.name):
            results, exit_code, _ = run_analysis_task(task, lf, iterator())

    assert len(results) == 1
    assert exit_code == ExitCode.METRIC_ERROR
    assert results[0]["metric"] == "SLICE_EVALUATION_ERROR"
    assert "RuntimeError" in results[0]["value"]
    assert any(
        "Unexpected error during slice evaluation" in record.message
        for record in caplog.records
    )


def test_run_analysis_task_threshold_violation(caplog, registry_cleanup):
    """Test threshold violation detection and exit code."""
    from heldtospec.registry import register

    @register
    def test_metric_threshold(lf):
        return 5.0  # This will violate the min threshold of 10

    task = AnalysisTask(
        name="test_task",
        data_source_name="test_source",
        scope="table",
        default_metrics=["test_metric_threshold"],
        thresholds={"test_metric_threshold": ThresholdRule(min=10.0)},
    )

    lf = pl.LazyFrame({"a": [1, 2, 3]})

    def iterator():
        yield lf, {"slice_id": 1}

    with caplog.at_level(logging.ERROR, logger=heldtospec_logger.name):
        results, exit_code, _ = run_analysis_task(task, lf, iterator())

    assert len(results) == 1
    assert exit_code == ExitCode.THRESHOLD_VIOLATION
    assert results[0]["metric"] == "test_metric_threshold"
    assert results[0]["value"] == 5.0

    # Check that threshold violation was logged
    error_records = [r for r in caplog.records if r.levelname == "ERROR"]
    assert any("Threshold violation" in record.message for record in error_records)


def test_run_analysis_task_no_slices(caplog, registry_cleanup):
    """Test warning when iterator yields no slices."""
    from heldtospec.registry import register

    @register
    def test_metric_no_slices(lf):
        return 42

    task = AnalysisTask(
        name="test_task",
        data_source_name="test_source",
        scope="slice_aggregate",
        default_metrics=["test_metric_no_slices"],
    )

    lf = pl.LazyFrame({"a": [1, 2, 3]})

    def iterator():
        return
        yield  # Generator that yields nothing

    with caplog.at_level(logging.WARNING, logger=heldtospec_logger.name):
        results, exit_code, _ = run_analysis_task(task, lf, iterator())

    assert [result["metric"] for result in results] == ["EVALUATOR_SETUP_ERROR"]
    assert exit_code == ExitCode.METRIC_ERROR
    assert any("yielded no data slices" in record.message for record in caplog.records)


class TestAThresholdThatCannotBeEvaluatedSaysSo:
    """A configured rule that cannot be applied was skipped in silence.

    `check_thresholds` coerces the value to a number and, when that fails,
    `continue`s. Skipping is right - `scope: each_column` broadcasts a
    task-level rule across every column, so a numeric threshold meeting a
    string column is ordinary and must not fail the run. Skipping *silently*
    is not: the user wrote a gate and nothing said it did not run.

        thresholds: {judge_expert_score_consistency: {max: 0.1}}
        -> the metric returned value=None (its numbers were in `details`)
        -> no violation, no warning, exit 0
    """

    def _run(self, value, caplog):
        import logging

        from heldtospec.config import ThresholdRule
        from heldtospec.validation.thresholds import check_thresholds

        with caplog.at_level(logging.WARNING):
            violations = check_thresholds(
                [{"metric": "m", "column": "c", "value": value}],
                {"m": ThresholdRule(max=0.1)},
                {},
            )
        return violations, caplog.text

    def test_a_none_value_warns_and_does_not_violate(self, caplog):
        violations, text = self._run(None, caplog)
        assert violations == []
        assert "was not evaluated" in text
        assert "'m'" in text and "'c'" in text
        assert "max=0.1" in text

    def test_a_non_numeric_string_warns(self, caplog):
        violations, text = self._run("not a number", caplog)
        assert violations == []
        assert "was not evaluated" in text

    def test_an_error_value_warns(self, caplog):
        violations, text = self._run("ERROR: metric blew up", caplog)
        assert violations == []
        assert "was not evaluated" in text

    def test_a_numeric_value_is_evaluated_and_silent(self, caplog):
        violations, text = self._run(5.0, caplog)
        assert len(violations) == 1
        assert "was not evaluated" not in text

    def test_a_numeric_value_inside_the_bound_is_silent(self, caplog):
        violations, text = self._run(0.05, caplog)
        assert violations == []
        assert "was not evaluated" not in text

    def test_no_rule_means_no_warning(self, caplog):
        """Most rows have no threshold at all; those must stay quiet."""
        import logging

        from heldtospec.validation.thresholds import check_thresholds

        with caplog.at_level(logging.WARNING):
            violations = check_thresholds(
                [{"metric": "m", "column": "c", "value": None}], {}, {}
            )
        assert violations == []
        assert "was not evaluated" not in caplog.text

    def test_the_warning_names_every_bound_that_was_set(self, caplog):
        import logging

        from heldtospec.config import ThresholdRule
        from heldtospec.validation.thresholds import check_thresholds

        with caplog.at_level(logging.WARNING):
            check_thresholds(
                [{"metric": "m", "value": None}],
                {"m": ThresholdRule(min=1.0, max=9.0)},
                {},
            )
        assert "min=1.0" in caplog.text
        assert "max=9.0" in caplog.text
