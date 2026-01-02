# tests/unit/test_config_metric_parameters.py
"""Tests for parameterized metric configuration support (Task 3.2.3)."""

import pytest
import yaml

from quivra.config import AnalysisTask, ParameterizedMetric, RootConfig
from quivra.config_utils import get_all_metrics_from_task, parse_metric_spec
from quivra.errors import ConfigError
from quivra.registry import register
from quivra.validator import validate_metric_parameters


@pytest.fixture(autouse=True)
def clear_registry():
    """Clear registry before each test."""
    from quivra import registry

    registry._REGISTRY.clear()
    yield
    registry._REGISTRY.clear()


# --- Tests for parse_metric_spec() ---


def test_parse_simple_metric_string():
    """Test parsing simple string metric (backward compatible)."""
    name, params = parse_metric_spec("row_count")
    assert name == "row_count"
    assert params == {}


def test_parse_parameterized_metric_dict():
    """Test parsing parameterized metric as dict."""
    spec = {"name": "regex_match", "parameters": {"pattern": "^[A-Z]+$"}}
    name, params = parse_metric_spec(spec)
    assert name == "regex_match"
    assert params == {"pattern": "^[A-Z]+$"}


def test_parse_parameterized_metric_object():
    """Test parsing ParameterizedMetric Pydantic object."""
    spec = ParameterizedMetric(
        name="regex_match", parameters={"pattern": "^[A-Z]+$", "case_sensitive": True}
    )
    name, params = parse_metric_spec(spec)
    assert name == "regex_match"
    assert params == {"pattern": "^[A-Z]+$", "case_sensitive": True}


def test_parse_parameterized_metric_without_parameters():
    """Test parsing parameterized metric dict without parameters field."""
    spec = {"name": "column_mean"}
    name, params = parse_metric_spec(spec)
    assert name == "column_mean"
    assert params == {}


def test_parse_metric_spec_invalid_dict_no_name():
    """Test that dict without 'name' field raises error."""
    with pytest.raises(ConfigError, match="must have 'name' field"):
        parse_metric_spec({"parameters": {"foo": "bar"}})


def test_parse_metric_spec_invalid_type():
    """Test that invalid spec type raises error."""
    with pytest.raises(ConfigError, match="Invalid metric spec format"):
        parse_metric_spec(123)  # Integer not allowed


def test_parse_metric_spec_empty_parameters():
    """Test parsing metric with explicit empty parameters dict."""
    spec = {"name": "row_count", "parameters": {}}
    name, params = parse_metric_spec(spec)
    assert name == "row_count"
    assert params == {}


# --- Tests for get_all_metrics_from_task() ---


def test_get_all_metrics_simple_strings():
    """Test extracting simple string metrics from task."""
    task = AnalysisTask(
        name="test_task",
        data_source_name="ds1",
        data_view_strategy="column_global",
        default_metrics=["row_count", "column_mean"],
    )
    metrics = get_all_metrics_from_task(task)
    assert metrics == [("row_count", {}), ("column_mean", {})]


def test_get_all_metrics_mixed_format():
    """Test extracting mixed simple and parameterized metrics."""
    task = AnalysisTask(
        name="test_task",
        data_source_name="ds1",
        data_view_strategy="column_global",
        default_metrics=[
            "row_count",
            {"name": "regex_match", "parameters": {"pattern": "^[A-Z]+$"}},
        ],
    )
    metrics = get_all_metrics_from_task(task)
    assert len(metrics) == 2
    assert metrics[0] == ("row_count", {})
    assert metrics[1] == ("regex_match", {"pattern": "^[A-Z]+$"})


def test_get_all_metrics_from_column_metrics():
    """Test extracting metrics from column_metrics rules."""
    task = AnalysisTask(
        name="test_task",
        data_source_name="ds1",
        data_view_strategy="column_global",
        default_metrics=["row_count"],
        column_metrics=[
            {
                "cols": ["email"],
                "metrics": [
                    {"name": "regex_match", "parameters": {"pattern": "@.*"}},
                ],
            }
        ],
    )
    metrics = get_all_metrics_from_task(task)
    assert len(metrics) == 2
    assert metrics[0] == ("row_count", {})
    assert metrics[1] == ("regex_match", {"pattern": "@.*"})


def test_get_all_metrics_empty_task():
    """Test extracting metrics from task with no metrics defined."""
    task = AnalysisTask(
        name="test_task",
        data_source_name="ds1",
        data_view_strategy="column_global",
    )
    metrics = get_all_metrics_from_task(task)
    assert metrics == []


# --- Tests for validate_metric_parameters() ---


def test_validate_metric_parameters_no_schema():
    """Test validation passes for metric without param_schema."""

    @register
    def simple_metric(_df):
        return 42

    # Should not raise - metric has no param_schema
    validate_metric_parameters("simple_metric", {})


def test_validate_metric_parameters_no_schema_with_params():
    """Test validation fails when parameters provided for metric without param_schema."""

    @register
    def simple_metric(_df):
        return 42

    with pytest.raises(ConfigError, match="does not accept parameters"):
        validate_metric_parameters("simple_metric", {"bad_param": 123})


def test_validate_metric_parameters_required_provided():
    """Test validation passes when required parameters are provided."""

    @register(
        param_schema={
            "pattern": {"type": str, "required": True, "description": "Regex pattern"}
        }
    )
    def regex_metric(_df, pattern):
        return pattern

    # Should not raise - required parameter provided
    validate_metric_parameters("regex_metric", {"pattern": "^[A-Z]+$"})


def test_validate_metric_parameters_required_missing():
    """Test validation fails when required parameter is missing."""

    @register(
        param_schema={
            "threshold": {
                "type": int,
                "required": True,
                "description": "Threshold value",
            }
        }
    )
    def threshold_metric(_df, threshold):
        return threshold

    with pytest.raises(ConfigError, match="missing required parameter"):
        validate_metric_parameters("threshold_metric", {})


def test_validate_metric_parameters_unknown_param():
    """Test validation fails when unknown parameter is provided."""

    @register(
        param_schema={
            "pattern": {"type": str, "required": True, "description": "Pattern"}
        }
    )
    def regex_metric(_df, pattern):
        return pattern

    with pytest.raises(ConfigError, match="unknown parameters"):
        validate_metric_parameters("regex_metric", {"bad_param": 123, "pattern": "x"})


def test_validate_metric_parameters_type_mismatch():
    """Test validation fails when parameter type doesn't match."""

    @register(
        param_schema={
            "count": {"type": int, "required": True, "description": "Count"}
        }
    )
    def count_metric(_df, count):
        return count

    with pytest.raises(ConfigError, match="expected type int, got str"):
        validate_metric_parameters("count_metric", {"count": "not_an_int"})


def test_validate_metric_parameters_optional_with_default():
    """Test validation passes when optional parameter is omitted."""

    @register(
        param_schema={
            "threshold": {
                "type": int,
                "required": False,
                "default": 10,
                "description": "Threshold",
            }
        }
    )
    def optional_metric(_df, threshold=10):
        return threshold

    # Should not raise - optional parameter can be omitted
    validate_metric_parameters("optional_metric", {})
    
    # Should also work when provided
    validate_metric_parameters("optional_metric", {"threshold": 20})


def test_validate_metric_parameters_multiple_params():
    """Test validation with multiple parameters."""

    @register(
        param_schema={
            "pattern": {"type": str, "required": True, "description": "Pattern"},
            "case_sensitive": {
                "type": bool,
                "required": False,
                "default": True,
                "description": "Case sensitive",
            },
            "max_length": {
                "type": int,
                "required": False,
                "default": 100,
                "description": "Max length",
            },
        }
    )
    def multi_param_metric(_df, pattern, case_sensitive=True, max_length=100):
        return pattern

    # Valid: all required, some optional
    validate_metric_parameters(
        "multi_param_metric", {"pattern": "^[A-Z]+$", "case_sensitive": False}
    )
    
    # Valid: only required
    validate_metric_parameters("multi_param_metric", {"pattern": "test"})
    
    # Invalid: missing required
    with pytest.raises(ConfigError, match="missing required parameter"):
        validate_metric_parameters("multi_param_metric", {"case_sensitive": True})


# --- Tests for Config Model (Pydantic) ---


def test_analysis_task_with_string_metrics():
    """Test AnalysisTask accepts simple string metrics (backward compatible)."""
    task = AnalysisTask(
        name="test",
        data_source_name="ds1",
        data_view_strategy="column_global",
        default_metrics=["row_count", "column_mean"],
    )
    assert len(task.default_metrics) == 2
    assert task.default_metrics[0] == "row_count"
    assert task.default_metrics[1] == "column_mean"


def test_analysis_task_with_parameterized_metrics():
    """Test AnalysisTask accepts parameterized metric dicts."""
    task = AnalysisTask(
        name="test",
        data_source_name="ds1",
        data_view_strategy="column_global",
        default_metrics=[
            {"name": "regex_match", "parameters": {"pattern": "^[A-Z]+$"}},
        ],
    )
    assert len(task.default_metrics) == 1
    # Pydantic should parse this into ParameterizedMetric object
    metric = task.default_metrics[0]
    assert isinstance(metric, ParameterizedMetric)
    assert metric.name == "regex_match"
    assert metric.parameters == {"pattern": "^[A-Z]+$"}


def test_analysis_task_mixed_metrics():
    """Test AnalysisTask accepts mixed string and parameterized metrics."""
    task = AnalysisTask(
        name="test",
        data_source_name="ds1",
        data_view_strategy="column_global",
        default_metrics=[
            "row_count",
            {"name": "regex_match", "parameters": {"pattern": "test"}},
            "column_mean",
        ],
    )
    assert len(task.default_metrics) == 3
    assert task.default_metrics[0] == "row_count"
    assert isinstance(task.default_metrics[1], ParameterizedMetric)
    assert task.default_metrics[2] == "column_mean"


def test_config_loading_from_yaml():
    """Test loading config from YAML with parameterized metrics."""
    yaml_content = """
data_sources:
  - name: test_ds
    files:
      - alias: f1
        path: test.csv

analysis_tasks:
  - name: test_task
    dataset: test_ds
    view: column_global
    default_metrics:
      - row_count
      - name: regex_match
        parameters:
          pattern: "^[A-Z]{3}$"
          case_sensitive: true
    """
    config_dict = yaml.safe_load(yaml_content)
    root = RootConfig.model_validate(config_dict)
    
    assert len(root.analysis_tasks) == 1
    task = root.analysis_tasks[0]
    assert len(task.default_metrics) == 2
    assert task.default_metrics[0] == "row_count"
    
    # Second metric should be ParameterizedMetric
    metric = task.default_metrics[1]
    assert isinstance(metric, ParameterizedMetric)
    assert metric.name == "regex_match"
    assert metric.parameters["pattern"] == "^[A-Z]{3}$"
    assert metric.parameters["case_sensitive"] is True


def test_column_metrics_with_parameters():
    """Test column_metrics accepts parameterized metrics."""
    yaml_content = """
data_sources:
  - name: test_ds
    files:
      - alias: f1
        path: test.csv

analysis_tasks:
  - name: test_task
    dataset: test_ds
    view: column_global
    column_metrics:
      - cols: ["email"]
        metrics:
          - name: regex_match
            parameters:
              pattern: "^[a-z]+@[a-z]+\\\\.[a-z]+$"
    """
    config_dict = yaml.safe_load(yaml_content)
    root = RootConfig.model_validate(config_dict)
    
    task = root.analysis_tasks[0]
    assert len(task.column_metrics) == 1
    rule = task.column_metrics[0]
    assert rule.cols == ["email"]
    assert len(rule.metrics) == 1
    
    metric = rule.metrics[0]
    assert isinstance(metric, ParameterizedMetric)
    assert metric.name == "regex_match"
    assert "pattern" in metric.parameters


def test_parameterized_metric_extra_fields_forbidden():
    """Test that ParameterizedMetric rejects extra fields."""
    with pytest.raises(Exception):  # Pydantic ValidationError
        ParameterizedMetric(
            name="test", parameters={}, invalid_field="should_fail"
        )


def test_backward_compatibility_existing_configs():
    """Test that existing configs with only string metrics still work."""
    yaml_content = """
data_sources:
  - name: old_ds
    files:
      - alias: csv
        path: data.csv

analysis_tasks:
  - name: old_task
    dataset: old_ds
    view: column_global
    default_metrics:
      - row_count
      - column_null_percentage
      - column_mean
    column_metrics:
      - cols: ["value1", "value2"]
        metrics:
          - column_stddev
          - column_max
    """
    config_dict = yaml.safe_load(yaml_content)
    root = RootConfig.model_validate(config_dict)
    
    # Should parse without errors
    task = root.analysis_tasks[0]
    assert len(task.default_metrics) == 3
    assert all(isinstance(m, str) for m in task.default_metrics)
    
    assert len(task.column_metrics) == 1
    rule = task.column_metrics[0]
    assert all(isinstance(m, str) for m in rule.metrics)
