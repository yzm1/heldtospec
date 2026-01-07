import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

import polars as pl
import pytest

from quivra.output.junit import JunitOutput


@dataclass
class MockValidationResult:
    results: pl.DataFrame
    violations: list[dict]


def test_junit_output_writing():
    # Mock data
    results_df = pl.DataFrame(
        {
            "analysis_task": ["task1", "task1", "task1"],
            "metric": ["row_count", "null_count", "column_mean"],
            "column": [None, "col_a", "col_b"],
            "value": ["100", "5", "ERROR: Something went wrong"],
        }
    )

    violations = [
        {
            "metric": "null_count",
            "column": "col_a",
            "value": 5,
            "threshold_type": "max",
            "threshold": 0,
        }
    ]

    result = MockValidationResult(results=results_df, violations=violations)

    with tempfile.TemporaryDirectory() as tmpdir:
        output_path = Path(tmpdir) / "results.xml"
        config = {"path": str(output_path)}

        output = JunitOutput()
        output.write(result, config)

        assert output_path.exists()

        # Parse XML
        tree = ET.parse(output_path)
        root = tree.getroot()

        assert root.tag == "testsuites"
        testsuite = root.find("testsuite")
        assert testsuite is not None
        assert testsuite.get("tests") == "3"
        assert testsuite.get("failures") == "1"
        assert testsuite.get("errors") == "1"

        testcases = testsuite.findall("testcase")
        assert len(testcases) == 3

        # Check row_count (Pass)
        tc_row = testcases[0]
        assert tc_row.get("name") == "row_count"
        assert len(tc_row) == 0  # No children = pass

        # Check null_count (Fail)
        tc_null = testcases[1]
        assert tc_null.get("name") == "null_count[col_a]"
        failure = tc_null.find("failure")
        assert failure is not None
        assert "violated max threshold 0" in failure.get("message")

        # Check column_mean (Error)
        tc_err = testcases[2]
        assert tc_err.get("name") == "column_mean[col_b]"
        error = tc_err.find("error")
        assert error is not None
        assert "Something went wrong" in error.get("message")


def test_junit_missing_path():
    output = JunitOutput()
    result = MockValidationResult(results=pl.DataFrame(), violations=[])
    with pytest.raises(ValueError, match="path"):
        output.write(result, {})
