"""Tests for quivra.stable module - Forward-compatible API."""

import polars as pl
import pytest

from quivra.stable import (
    STABLE_API_VERSION,
    ExitCode,
    MetricResult,
    QuivraError,
    RootConfig,
    ValidationResult,
    register,
    validate,
    validate_config,
)


class TestStableAPI:
    """Test stable API module structure and versioning."""

    def test_api_version_exists(self):
        """Test that STABLE_API_VERSION is defined."""
        assert STABLE_API_VERSION == "1.0"

    def test_stable_api_exports(self):
        """Test that all expected symbols are exported."""
        from quivra import stable

        expected_exports = {
            "STABLE_API_VERSION",
            "validate",
            "validate_config",
            "ValidationResult",
            "RootConfig",
            "QuivraError",
            "ExitCode",
            "MetricResult",
            "register",
        }

        assert set(stable.__all__) == expected_exports

    def test_stable_imports_work(self):
        """Test that all imports are resolvable."""
        # This test just verifies imports don't raise
        assert validate is not None
        assert validate_config is not None
        assert ValidationResult is not None
        assert RootConfig is not None
        assert QuivraError is not None
        assert ExitCode is not None
        assert MetricResult is not None
        assert register is not None


class TestValidationResult:
    """Test ValidationResult stable interface."""

    def test_validation_result_attributes(self):
        """Test that ValidationResult has stable attributes."""
        results_df = pl.DataFrame(
            {
                "metric": ["row_count"],
                "value": [1000],
            }
        )

        result = ValidationResult(
            passed=True,
            results=results_df,
            violations=[],
            exit_code=0,
        )

        assert result.passed is True
        assert isinstance(result.results, pl.DataFrame)
        assert len(result.results) == 1
        assert result.violations == []
        assert result.exit_code == 0

    def test_validation_result_repr(self):
        """Test ValidationResult string representation."""
        results_df = pl.DataFrame(
            {
                "metric": ["row_count"],
                "value": [1000],
            }
        )

        result = ValidationResult(
            passed=True,
            results=results_df,
            violations=[],
            exit_code=0,
        )

        repr_str = repr(result)
        assert "ValidationResult" in repr_str
        assert "passed=True" in repr_str
        assert "1 rows" in repr_str

    def test_validation_result_to_dict(self):
        """Test ValidationResult.to_dict() method."""
        results_df = pl.DataFrame(
            {
                "metric": ["row_count"],
                "value": [1000],
            }
        )

        result = ValidationResult(
            passed=True,
            results=results_df,
            violations=[],
            exit_code=0,
        )

        result_dict = result.to_dict()

        assert result_dict["passed"] is True
        assert result_dict["exit_code"] == 0
        assert result_dict["total_results"] == 1
        assert result_dict["violations"] == []
        assert isinstance(result_dict["results"], list)

    def test_validation_result_to_json(self):
        """Test ValidationResult.to_json() method."""
        results_df = pl.DataFrame(
            {
                "metric": ["row_count"],
                "value": [1000],
            }
        )

        result = ValidationResult(
            passed=True,
            results=results_df,
            violations=[],
            exit_code=0,
        )

        json_str = result.to_json()

        assert isinstance(json_str, str)
        assert '"passed": true' in json_str.lower()
        assert '"exit_code": 0' in json_str

    def test_validation_result_with_violations(self):
        """Test ValidationResult with violations."""
        results_df = pl.DataFrame(
            {
                "metric": ["row_count"],
                "value": [50],
            }
        )

        violations = [
            {
                "metric": "row_count",
                "column": None,
                "value": 50,
                "threshold_type": "min",
                "threshold": 100,
            }
        ]

        result = ValidationResult(
            passed=False,
            results=results_df,
            violations=violations,
            exit_code=3,
        )

        assert result.passed is False
        assert len(result.violations) == 1
        assert result.violations[0]["metric"] == "row_count"
        assert result.exit_code == 3


class TestMetricResult:
    """Test MetricResult stable interface."""

    def test_metric_result_creation(self):
        """Test creating a MetricResult."""
        result = MetricResult(value=100)

        assert result.value == 100
        assert result.error is None
        # details defaults to empty dict, not None
        assert result.details == {}

    def test_metric_result_with_error(self):
        """Test MetricResult with error."""
        result = MetricResult(value=None, error="Something went wrong")

        assert result.value is None
        assert result.error == "Something went wrong"

    def test_metric_result_with_details(self):
        """Test MetricResult with details."""
        result = MetricResult(
            value=0.95,
            details={"threshold": 0.9, "count": 950, "total": 1000},
        )

        assert result.value == 0.95
        assert result.details["threshold"] == 0.9
        assert result.details["count"] == 950


class TestRegisterDecorator:
    """Test register decorator for custom metrics."""

    def test_register_decorator_signature(self):
        """Test that register decorator accepts expected parameters."""

        # This should not raise
        @register(description="Test metric")
        def test_metric(df: pl.LazyFrame) -> MetricResult:
            return MetricResult(value=100)

        assert test_metric is not None

    def test_register_with_parameters(self):
        """Test register decorator with parameters."""

        @register(
            description="Test parameterized metric",
            parameters={
                "threshold": {
                    "type": float,
                    "required": True,
                    "description": "Threshold value",
                }
            },
        )
        def test_param_metric(df: pl.LazyFrame, threshold: float) -> MetricResult:
            return MetricResult(value=threshold)

        assert test_param_metric is not None


class TestErrorTypes:
    """Test stable error type interfaces."""

    def test_quivra_error(self):
        """Test QuivraError is available."""
        with pytest.raises(QuivraError):
            raise QuivraError("Test error")

    def test_exit_code_enum(self):
        """Test ExitCode enum values."""
        # These should not change in stable API
        assert ExitCode.SUCCESS == 0
        assert ExitCode.THRESHOLD_VIOLATION == 3


class TestBackwardCompatibility:
    """Test backward compatibility guarantees."""

    def test_stable_api_matches_main_api(self):
        """Test that stable API wraps main API correctly."""
        from quivra import api as main_api
        from quivra import metric_result, stable

        # Functions are wrappers that call the main API
        assert callable(stable.validate)
        assert callable(stable.validate_config)

        # Classes should inherit from main API
        assert issubclass(stable.ValidationResult, main_api.ValidationResult)
        assert issubclass(stable.MetricResult, metric_result.MetricResult)

    def test_stable_api_version_format(self):
        """Test API version follows semantic versioning."""
        version_parts = STABLE_API_VERSION.split(".")
        assert len(version_parts) == 2
        assert all(part.isdigit() for part in version_parts)


class TestDocumentation:
    """Test that stable API is well-documented."""

    def test_module_docstring(self):
        """Test module has comprehensive docstring."""
        import quivra.stable

        assert quivra.stable.__doc__ is not None
        assert "Stable API" in quivra.stable.__doc__
        assert "STABLE_API_VERSION" in quivra.stable.__doc__

    def test_function_docstrings(self):
        """Test all functions have docstrings."""
        assert validate.__doc__ is not None
        assert "Stability:" in validate.__doc__

        assert validate_config.__doc__ is not None
        assert "Stability:" in validate_config.__doc__

    def test_class_docstrings(self):
        """Test all classes have docstrings."""
        assert ValidationResult.__doc__ is not None
        assert "Stability:" in ValidationResult.__doc__

        assert MetricResult.__doc__ is not None
        assert "Stability:" in MetricResult.__doc__

    def test_stability_guarantees_documented(self):
        """Test that stability guarantees are clearly documented."""
        import quivra.stable

        module_doc = quivra.stable.__doc__

        # Should mention breaking changes
        assert "breaking" in module_doc.lower() or "compatibility" in module_doc.lower()

        # Should mention version compatibility
        assert "version" in module_doc.lower()


class TestUsageExamples:
    """Test usage examples from documentation."""

    @pytest.mark.skip(reason="Integration test too slow for unit test suite")
    def test_basic_usage_example(self, tmp_path):
        """Test the basic usage example from module docstring."""
        # Create a minimal config file
        config_path = tmp_path / "test_config.yaml"
        config_path.write_text(
            """
sources:
  - name: test_data
    files:
      - alias: main
        path: test.csv

validate:
  - name: basic_check
    dataset: test_data
    scope: table
    checks:
      - row_count
"""
        )

        # Create test data
        test_csv = tmp_path / "test.csv"
        test_csv.write_text("col1,col2\n1,2\n3,4\n")

        # This should work as per documentation
        # Using validate_config_only to keep test fast
        from quivra.stable import ValidationResult, validate

        result = validate(str(config_path), validate_config_only=True)
        assert isinstance(result, ValidationResult)

    def test_metric_registration_example(self):
        """Test custom metric registration example."""
        from quivra.stable import MetricResult, register

        @register(description="Count rows")
        def count_rows(df: pl.LazyFrame) -> MetricResult:
            count = df.select(pl.len()).collect().item()
            return MetricResult(value=count)

        # Verify metric can be called
        test_df = pl.LazyFrame({"col1": [1, 2, 3]})
        result = count_rows(test_df)

        assert isinstance(result, MetricResult)
        assert result.value == 3
