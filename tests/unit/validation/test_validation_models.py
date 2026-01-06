import json
from dataclasses import asdict
from datetime import datetime

import pytest

from quivra.validation import (
    MetricValidationResult,
    ValidationErrorCode,
    ValidationIssue,
    ValidationResult,
    ValidationSummary,
)


def test_validation_model_instantiation():
    """Test that we can instantiate the models."""
    res = ValidationResult(
        summary=ValidationSummary(
            status="failed",
            total_metrics=10,
            passed=8,
            failed=2,
            skipped=0,
            error=0,
            duration_seconds=1.5,
        )
    )
    assert res.validation_id is not None
    assert isinstance(res.timestamp, datetime)
    assert res.summary.status == "failed"


def test_metric_validation_result_structure():
    """Test the structure of metric results."""
    metric = MetricValidationResult(
        name="row_count",
        source="users",
        status="failed",
        expected={"min": 1000},
        actual=500,
        message="Too few rows",
        issue=ValidationIssue(
            code=ValidationErrorCode.INVALID_THRESHOLD,
            message="Threshold not met",
            severity="error",
        ),
    )

    assert metric.status == "failed"
    assert metric.issue.code == ValidationErrorCode.INVALID_THRESHOLD
    assert str(metric.issue.code) == "E1005"


def test_json_serialization_check():
    """Test that models can be converted to dict/json (precursor to formatter)."""
    # Note: dataclasses are not automatically JSON serializable if they contain datetime/enum
    # This test just checks asdict works

    issue = ValidationIssue(
        code=ValidationErrorCode.CONFIG_MISSING, message="Missing config"
    )
    d = asdict(issue)
    assert d["code"] == ValidationErrorCode.CONFIG_MISSING
    assert d["code"].value == "E1002"
