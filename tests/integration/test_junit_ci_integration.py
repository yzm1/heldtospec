"""Integration tests for JUnit XML output with CI systems.

This module tests that JUnit XML output from Quivra validation is compatible
with common CI systems like GitHub Actions, Jenkins, GitLab CI, etc.
"""

import subprocess
import sys
import tempfile
from pathlib import Path

import pytest


def test_junit_ci_integration():
    """Test JUnit output produces valid CI-compatible XML."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)

        # Create test data
        data_path = tmpdir_path / "test.csv"
        data_path.write_text("id,value\n1,10\n2,20\n3,30\n")

        # Create config
        config_path = tmpdir_path / "config.yaml"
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
    scope: each_column
    checks:
      - row_count
      - column_null_percentage
"""
        )

        # Output path
        junit_path = tmpdir_path / "junit-results.xml"

        # Run validation with JUnit output
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "quivra",
                "-c",
                str(config_path),
                "--format",
                "junit",
                "--out",
                str(junit_path),
            ],
            capture_output=True,
            text=True,
            cwd=tmpdir,
        )

        # Should succeed
        assert result.returncode == 0, f"Command failed: {result.stderr}"

        # Verify JUnit file was created
        assert junit_path.exists(), "JUnit XML file not created"

        # Validate XML structure
        import xml.etree.ElementTree as ET

        tree = ET.parse(junit_path)
        root = tree.getroot()

        # Verify required JUnit structure for CI systems
        assert root.tag == "testsuites", f"Expected testsuites root, got {root.tag}"

        # CI systems require these attributes
        assert "name" in root.attrib, "testsuites missing 'name' attribute"
        assert "tests" in root.attrib, "testsuites missing 'tests' attribute"
        assert "failures" in root.attrib, "testsuites missing 'failures' attribute"
        assert "errors" in root.attrib, "testsuites missing 'errors' attribute"
        assert "time" in root.attrib, "testsuites missing 'time' attribute"

        # Check testsuite elements
        testsuites = root.findall("testsuite")
        assert len(testsuites) > 0, "No testsuites found"

        for ts in testsuites:
            assert "name" in ts.attrib, "testsuite missing 'name' attribute"
            assert "tests" in ts.attrib, "testsuite missing 'tests' attribute"
            assert "failures" in ts.attrib, "testsuite missing 'failures' attribute"
            assert "errors" in ts.attrib, "testsuite missing 'errors' attribute"
            assert "time" in ts.attrib, "testsuite missing 'time' attribute"

        # Check testcase elements
        testcases = root.findall(".//testcase")
        assert len(testcases) > 0, "No testcases found"

        for tc in testcases:
            assert "name" in tc.attrib, "testcase missing 'name' attribute"
            assert "classname" in tc.attrib, "testcase missing 'classname' attribute"
            assert "time" in tc.attrib, "testcase missing 'time' attribute"

        # Verify counts match
        total_tests = int(root.attrib["tests"])
        total_failures = int(root.attrib["failures"])
        total_errors = int(root.attrib["errors"])

        # Count actual testcases
        assert len(testcases) == total_tests, (
            "Mismatch between tests count and testcases"
        )

        # For successful run, expect no failures or errors
        assert total_failures == 0, "Expected no failures"
        assert total_errors == 0, "Expected no errors"


def test_junit_parseable_by_xmllint():
    """Test JUnit output is valid XML parseable by standard XML tools.

    This simulates what CI systems do when parsing JUnit XML.
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)

        # Create test data
        data_path = tmpdir_path / "test.csv"
        data_path.write_text("id,value\n1,10\n2,20\n")

        # Create config
        config_path = tmpdir_path / "config.yaml"
        config_path.write_text(
            """
sources:
  - name: test_data
    files:
      - alias: main
        path: test.csv

validate:
  - name: xml_test
    dataset: test_data
    scope: column_global
    checks:
      - row_count
"""
        )

        # Output path
        junit_path = tmpdir_path / "junit-results.xml"

        # Run validation
        subprocess.run(
            [
                sys.executable,
                "-m",
                "quivra",
                "-c",
                str(config_path),
                "--format",
                "junit",
                "--out",
                str(junit_path),
            ],
            capture_output=True,
            text=True,
            cwd=tmpdir,
            check=True,
        )

        # Verify XML is well-formed using xmllint (if available)
        try:
            result = subprocess.run(
                ["xmllint", "--noout", str(junit_path)],
                capture_output=True,
                text=True,
            )
            # If xmllint is available, it should succeed
            assert result.returncode == 0, f"xmllint validation failed: {result.stderr}"
        except FileNotFoundError:
            # xmllint not available, skip this part
            pytest.skip("xmllint not available")


def test_junit_ci_integration_failure():
    """Test JUnit output with failing validation produces valid CI XML with failures."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)

        # Create test data
        data_path = tmpdir_path / "test.csv"
        data_path.write_text("id,value\n1,10\n2,20\n")

        # Create config with failing checks
        config_path = tmpdir_path / "config.yaml"
        config_path.write_text(
            """
sources:
  - name: test_data
    files:
      - alias: main
        path: test.csv

validate:
  - name: failing_check
    dataset: test_data
    scope: column_global
    checks:
      - row_count
    thresholds:
      row_count:
        max: 0
"""
        )

        # Output path
        junit_path = tmpdir_path / "junit-results.xml"

        # Run validation with JUnit output
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "quivra",
                "-c",
                str(config_path),
                "--format",
                "junit",
                "--out",
                str(junit_path),
            ],
            capture_output=True,
            text=True,
            cwd=tmpdir,
        )

        # Should fail
        assert result.returncode != 0, "Expected validation to fail"

        # Verify JUnit file was created
        assert junit_path.exists(), "JUnit XML file not created"

        # Validate XML structure with failures
        import xml.etree.ElementTree as ET

        tree = ET.parse(junit_path)
        root = tree.getroot()

        # Verify required JUnit structure
        assert root.tag == "testsuites"

        # Check that failures are recorded
        failures = int(root.attrib.get("failures", "0"))
        assert failures > 0, f"Expected failures > 0, got {failures}"

        # Find failure elements
        failure_elements = root.findall(".//failure")
        assert len(failure_elements) > 0, "No failure elements found"

        # Verify failure elements have required attributes and text
        for failure in failure_elements:
            assert "message" in failure.attrib, "failure missing 'message' attribute"
            assert "type" in failure.attrib, "failure missing 'type' attribute"
            assert failure.text, "failure element has no text content"


def test_junit_ci_integration_error():
    """Test JUnit output with validation errors produces valid CI XML with errors."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)

        # Create test data
        data_path = tmpdir_path / "test.csv"
        data_path.write_text("id,value\n1,10\n2,20\n")

        # Create config with error (invalid metric name)
        config_path = tmpdir_path / "config.yaml"
        config_path.write_text(
            """
sources:
  - name: test_data
    files:
      - alias: main
        path: test.csv

validate:
  - name: error_check
    dataset: test_data
    scope: column_global
    checks:
      - nonexistent_metric
"""
        )

        # Output path
        junit_path = tmpdir_path / "junit-results.xml"

        # Run validation with JUnit output
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "quivra",
                "-c",
                str(config_path),
                "--format",
                "junit",
                "--out",
                str(junit_path),
            ],
            capture_output=True,
            text=True,
            cwd=tmpdir,
        )

        # Should fail
        assert result.returncode != 0, "Expected validation to fail"

        # Verify JUnit file was created
        assert junit_path.exists(), "JUnit XML file not created"

        # Validate XML structure
        import xml.etree.ElementTree as ET

        tree = ET.parse(junit_path)
        root = tree.getroot()

        # Verify required JUnit structure
        assert root.tag == "testsuites"

        # Check for error or failure counts
        errors = int(root.attrib.get("errors", "0"))
        failures = int(root.attrib.get("failures", "0"))
        assert errors + failures > 0, (
            f"Expected errors or failures > 0, got errors={errors}, failures={failures}"
        )


def test_junit_parseable_by_xmllint():
    """Test JUnit output is valid XML parseable by standard XML tools.

    This simulates what CI systems do when parsing JUnit XML.
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)

        # Create test data
        data_path = tmpdir_path / "test.csv"
        data_path.write_text("id,value\n1,10\n2,20\n")

        # Create config
        config_path = tmpdir_path / "config.yaml"
        config_path.write_text(
            """
sources:
  - name: test_data
    files:
      - alias: main
        path: test.csv

validate:
  - name: xml_test
    dataset: test_data
    scope: column_global
    checks:
      - row_count
"""
        )

        # Output path
        junit_path = tmpdir_path / "junit-results.xml"

        # Run validation
        _run = subprocess.run(
            [
                sys.executable,
                "-m",
                "quivra",
                "-c",
                str(config_path),
                "--format",
                "junit",
                "--out",
                str(junit_path),
            ],
            capture_output=True,
            text=True,
            cwd=tmpdir,
        )
        assert _run.returncode == 0, f"quivra failed (rc={_run.returncode}): {_run.stderr}"

        # Verify XML is well-formed using xmllint (if available)
        try:
            result = subprocess.run(
                ["xmllint", "--noout", str(junit_path)],
                capture_output=True,
                text=True,
            )
            # If xmllint is available, it should succeed
            assert result.returncode == 0, f"xmllint validation failed: {result.stderr}"
        except FileNotFoundError:
            # xmllint not available, skip this part
            pytest.skip("xmllint not available")


def test_junit_github_actions_compatible():
    """Test JUnit output is compatible with GitHub Actions test reporting.

    GitHub Actions requires specific JUnit structure for test result annotations.
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)

        # Create test data
        data_path = tmpdir_path / "test.csv"
        data_path.write_text("id,value\n1,10\n")

        # Create config with mixed results
        config_path = tmpdir_path / "config.yaml"
        config_path.write_text(
            """
sources:
  - name: test_data
    files:
      - alias: main
        path: test.csv

validate:
  - name: mixed_check
    dataset: test_data
    scope: column_global
    checks:
      - row_count
    thresholds:
      row_count:
        max: 0
"""
        )

        # Output path
        junit_path = tmpdir_path / "junit-results.xml"

        # Run validation
        subprocess.run(
            [
                sys.executable,
                "-m",
                "quivra",
                "-c",
                str(config_path),
                "--format",
                "junit",
                "--out",
                str(junit_path),
            ],
            capture_output=True,
            text=True,
            cwd=tmpdir,
        )

        # Verify file exists
        assert junit_path.exists()

        # Parse and verify GitHub Actions compatible structure
        import xml.etree.ElementTree as ET

        tree = ET.parse(junit_path)
        root = tree.getroot()

        # GitHub Actions expects:
        # - testsuites root element
        # - testsuite children with test counts
        # - testcase elements with name and classname
        # - failure elements for failed tests

        assert root.tag == "testsuites"

        # Each testsuite should have proper aggregation
        for ts in root.findall("testsuite"):
            tests = int(ts.attrib["tests"])
            failures = int(ts.attrib["failures"])
            errors = int(ts.attrib["errors"])

            # Count actual testcases
            testcases = ts.findall("testcase")
            assert len(testcases) == tests, "Mismatch between tests count and testcases"

            # Count actual failures
            actual_failures = sum(
                1 for tc in testcases if tc.find("failure") is not None
            )
            assert actual_failures == failures, (
                f"Mismatch between failures count ({failures}) and actual failures ({actual_failures})"
            )

            # Count actual errors
            actual_errors = sum(1 for tc in testcases if tc.find("error") is not None)
            assert actual_errors == errors, (
                f"Mismatch between errors count ({errors}) and actual errors ({actual_errors})"
            )
