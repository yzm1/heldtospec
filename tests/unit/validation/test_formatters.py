import json
import io
from datetime import datetime

import pytest
import yaml

from quivra.validation import (
    JsonFormatter,
    MetricValidationResult,
    ValidationErrorCode,
    ValidationIssue,
    ValidationResult,
    ValidationSummary,
    YamlFormatter,
)

@pytest.fixture
def sample_result():
    return ValidationResult(
        validation_id="test-id-123",
        timestamp=datetime.utcnow(),
        summary=ValidationSummary(
            status="failed",
            total_metrics=2,
            passed=1,
            failed=1,
            skipped=0,
            error=0,
            duration_seconds=1.0,
        ),
        metrics=[
            MetricValidationResult(
                name="test_metric",
                source="test_source",
                status="failed",
                issue=ValidationIssue(
                    code=ValidationErrorCode.CONFIG_INVALID,
                    message="Invalid config",
                    severity="error"
                )
            )
        ]
    )

def test_json_formatter(sample_result):
    formatter = JsonFormatter()
    stream = io.StringIO()
    formatter.write(sample_result, stream)
    
    output = stream.getvalue()
    data = json.loads(output)
    
    assert data["validation_id"] == "test-id-123"
    assert data["summary"]["status"] == "failed"
    assert len(data["metrics"]) == 1
    assert data["metrics"][0]["issue"]["code"] == "E1001"

def test_yaml_formatter(sample_result):
    formatter = YamlFormatter()
    stream = io.StringIO()
    formatter.write(sample_result, stream)
    
    output = stream.getvalue()
    data = yaml.safe_load(output)
    
    assert data["validation_id"] == "test-id-123"
    assert data["summary"]["status"] == "failed"
    assert len(data["metrics"]) == 1
    assert data["metrics"][0]["issue"]["code"] == "E1001"
