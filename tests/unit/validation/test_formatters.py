import io
import json
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import pytest
import yaml

from heldtospec.validation import (
    ConfigValidationReport,
    JsonFormatter,
    JunitFormatter,
    MetricValidationResult,
    ValidationErrorCode,
    ValidationIssue,
    ValidationSummary,
    YamlFormatter,
)


@pytest.fixture
def sample_result():
    return ConfigValidationReport(
        validation_id="test-id-123",
        timestamp=datetime.now(timezone.utc),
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
                    severity="error",
                ),
            )
        ],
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


def test_junit_formatter(sample_result):
    formatter = JunitFormatter()
    stream = io.StringIO()
    formatter.write(sample_result, stream)

    output = stream.getvalue()

    # Simple XML validation
    root = ET.fromstring(output)
    assert root.tag == "testsuites"
    assert root.attrib["tests"] == "2"
    assert root.attrib["failures"] == "1"

    ts = root.find("testsuite")
    assert ts is not None
    assert ts.attrib["name"] == "test_source"

    tc = ts.find("testcase")
    assert tc is not None
    assert tc.attrib["name"] == "test_metric"

    failure = tc.find("failure")
    assert failure is not None
    assert "Invalid config" in failure.attrib["message"]
