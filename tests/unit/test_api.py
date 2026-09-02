# tests/unit/test_api.py
"""Tests for the HeldToSpec Python API."""

import polars as pl
import pytest

from heldtospec import ValidationResult, validate, validate_config
from heldtospec.errors import ConfigError, ExitCode


class TestValidationResult:
    """Tests for ValidationResult dataclass."""

    def test_repr(self):
        """Test string representation."""
        result = ValidationResult(
            results=pl.DataFrame({"a": [1, 2, 3]}),
            violations=[],
            exit_code=0,
        )
        repr_str = repr(result)
        assert "passed=True" in repr_str
        assert "results=3 rows" in repr_str
        assert "violations=0" in repr_str

    def test_to_dict(self):
        """Test conversion to dictionary."""
        df = pl.DataFrame({"metric": ["test"], "value": [1.0]})
        violations = [{"metric": "test", "value": 1.0}]
        result = ValidationResult(
            results=df,
            violations=violations,
            exit_code=3,
        )
        d = result.to_dict()
        assert d["passed"] is False
        assert d["exit_code"] == 3
        assert d["total_results"] == 1
        assert d["violations"] == violations
        assert len(d["results"]) == 1

    def test_to_json(self):
        """Test JSON serialization."""
        result = ValidationResult(
            results=pl.DataFrame({"x": [1]}),
            violations=[],
            exit_code=0,
        )
        json_str = result.to_json()
        assert '"passed": true' in json_str
        assert '"exit_code": 0' in json_str

    def test_from_pipeline_normalizes_the_public_boundary(self):
        """CLI and library callers must construct the same concrete type."""

        class Violation:
            metric = "row_count"
            column = None
            value = 3
            threshold_type = "min"
            threshold = 10

        result = ValidationResult.from_pipeline(
            pl.DataFrame({"metric": ["row_count"], "value": [3]}),
            exit_code=3,
            violations=[Violation()],
            metadata={"run_id": "abc"},
        )

        assert type(result) is ValidationResult
        assert result.passed is False
        assert result.metadata["run_id"] == "abc"
        assert result.metadata["timestamp"].endswith("+00:00")
        assert result.violations == [
            {
                "metric": "row_count",
                "column": None,
                "value": 3,
                "threshold_type": "min",
                "threshold": 10,
                # A pluggable validator's explanation; `None` for an ordinary
                # threshold violation. Finding 447 - it was dropped here, so no
                # renderer could show it.
                "message": None,
            }
        ]
        assert result.to_dict()["schema_version"] == "2.0"

    def test_result_envelope_has_status_identity_outcomes_and_canonical_records(self):
        result = ValidationResult.from_pipeline(
            pl.DataFrame(
                {
                    "task_name": ["quality"],
                    "dataset": ["orders"],
                    "metric": ["row_count"],
                    "scope": ["table"],
                    "column": [None],
                    "value": [3],
                    "duration_ms": [1.25],
                }
            ),
            exit_code=3,
            violations=[
                {
                    "metric": "row_count",
                    "column": None,
                    "value": 3,
                    "threshold_type": "min",
                    "threshold": 10,
                }
            ],
            task_outcomes=[{"name": "quality", "status": "success"}],
        )
        result.record_action("json", "success")

        payload = result.to_dict()
        assert payload["status"] == "violation"
        assert payload["metadata"]["run_id"]
        assert payload["task_outcomes"] == [{"name": "quality", "status": "success"}]
        assert payload["action_outcomes"][0]["name"] == "json"
        record = payload["records"][0]
        assert record == {
            "task": "quality",
            "dataset": "orders",
            "metric": "row_count",
            "scope": "table",
            "column": None,
            "slice": {},
            "value": 3,
            "status": "failed",
            "duration_ms": 1.25,
            "details": {},
            "error": None,
            "metric_identity": {
                "name": "row_count",
                "plugin": "heldtospec",
                "module": record["metric_identity"]["module"],
            },
        }

    def test_to_json_is_standards_compliant_for_non_finite_values(self):
        result = ValidationResult(
            results=pl.DataFrame({"value": [float("inf"), float("nan")]}),
        )

        payload = result.to_json()

        assert "Infinity" in payload
        assert '"NaN"' in payload
        assert ": NaN" not in payload

    def test_action_errors_do_not_expose_credentials(self):
        result = ValidationResult.from_pipeline(pl.DataFrame(), exit_code=0)

        result.record_action(
            "webhook",
            "failure",
            error="connect failed for https://admin:supersecret@example.test",
        )

        assert "supersecret" not in result.to_json()
        assert "[REDACTED]" in result.action_outcomes[0]["error"]


class TestValidate:
    """Tests for the validate function."""

    def test_validate_with_path_string(self, tmp_path):
        """Test validate with a string path."""
        # Create minimal config
        config_file = tmp_path / "config.yaml"
        data_file = tmp_path / "data.csv"

        data_file.write_text("id,value\n1,100\n2,200\n")
        config_file.write_text(
            f"""
data_sources:
  - name: test
    files:
      - alias: data
        path: {data_file}

analysis_tasks:
  - name: check_values
    dataset: test
    scope: each_column
    column_metrics:
      - cols: [value]
        metrics:
          - column_min
"""
        )

        result = validate(str(config_file))
        assert isinstance(result, ValidationResult)
        assert result.results.shape[0] > 0

    def test_validate_with_path_object(self, tmp_path):
        """Test validate with a Path object."""
        config_file = tmp_path / "config.yaml"
        data_file = tmp_path / "data.csv"

        data_file.write_text("id,value\n1,100\n")
        config_file.write_text(
            f"""
data_sources:
  - name: test
    files:
      - alias: data
        path: {data_file}

analysis_tasks: []
"""
        )

        result = validate(config_file)
        assert isinstance(result, ValidationResult)
        assert result.passed is False
        assert result.exit_code == 1
        assert result.status == "config_error"

    def test_validate_with_threshold_violations(self, tmp_path):
        """Test that violations are correctly extracted."""
        config_file = tmp_path / "config.yaml"
        data_file = tmp_path / "data.csv"

        # Create data with a null value
        data_file.write_text("id,value\n1,100\n2,\n3,300\n")
        config_file.write_text(
            f"""
data_sources:
  - name: test
    files:
      - alias: data
        path: {data_file}

analysis_tasks:
  - name: check_nulls
    dataset: test
    scope: each_column
    column_metrics:
      - cols: [value]
        metrics:
          - column_null_percentage
    thresholds:
      column_null_percentage:
        max: 10.0
"""
        )

        result = validate(str(config_file))
        assert isinstance(result, ValidationResult)
        # 1 out of 3 = 33.33% null, should violate max 10%
        assert result.passed is False
        assert len(result.violations) == 1
        assert result.violations[0]["metric"] == "column_null_percentage"

    def test_validate_with_invalid_path(self):
        """Test error handling for missing config file."""
        with pytest.raises(ConfigError, match="Config file not found"):
            validate("/nonexistent/config.yaml")

    def test_validate_with_invalid_type(self):
        """Test error handling for invalid config type."""
        with pytest.raises(ConfigError, match="config must be"):
            validate(12345)  # type: ignore


class TestValidateConfig:
    """Tests for the validate_config function."""

    def test_validate_config_valid(self, tmp_path):
        """Test config validation with valid config."""
        config_file = tmp_path / "config.yaml"
        data_file = tmp_path / "data.csv"

        data_file.write_text("id,value\n1,100\n")
        config_file.write_text(
            f"""
data_sources:
  - name: test
    files:
      - alias: data
        path: {data_file}

analysis_tasks: []
"""
        )

        assert validate_config(str(config_file)) is True

    def test_validate_config_invalid_yaml(self, tmp_path):
        """Test config validation with invalid YAML."""
        config_file = tmp_path / "config.yaml"
        config_file.write_text("invalid: yaml: syntax: ::::")

        with pytest.raises(ConfigError):
            validate_config(str(config_file))


def test_passed_is_derived_and_cannot_contradict_the_exit_code():
    """`passed` was a constructor argument that `__post_init__` overwrote.

    `ValidationResult(passed=False, ...)` produced a result reporting
    `passed=True`, silently, and two call sites in this repository did
    exactly that -- one of them building a result that rendered a green
    PASSED badge above its own list of violations. An argument whose value is
    always discarded cannot be supplied correctly, only ignored, so it is not
    accepted at all now.
    """
    frame = pl.DataFrame({"metric": ["row_count"], "value": [3.0]})

    with pytest.raises(TypeError, match="passed"):
        ValidationResult(passed=False, results=frame)  # type: ignore[call-arg]

    assert ValidationResult(results=frame).passed is True
    assert (
        ValidationResult(results=frame, exit_code=ExitCode.THRESHOLD_VIOLATION).passed
        is False
    )


def test_promoting_the_exit_code_flips_passed():
    """`promote_exit_code` used to assign `passed = False` beside the code.

    Now only the exit code moves and `passed` follows it, so the two cannot
    drift apart. SUCCESS has the lowest precedence, which is what makes that
    branch unable to produce a passing result.
    """
    result = ValidationResult(results=pl.DataFrame({"metric": ["row_count"]}))
    assert result.passed is True

    result.promote_exit_code(ExitCode.PLUGIN_ERROR)

    assert result.exit_code == ExitCode.PLUGIN_ERROR
    assert result.passed is False
    assert result.to_dict()["passed"] is False


def test_a_failed_required_action_flips_passed_through_record_action():
    """The route real callers take: a required action that failed."""
    result = ValidationResult(results=pl.DataFrame({"metric": ["row_count"]}))

    result.record_action(
        "notify", "failure", required=True, failure_exit_code=ExitCode.PLUGIN_ERROR
    )

    assert result.passed is False
    # The data-quality verdict is preserved separately and must not move.
    assert result.validation_exit_code == ExitCode.SUCCESS
