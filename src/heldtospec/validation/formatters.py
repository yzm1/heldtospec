import json
from abc import ABC, abstractmethod
from dataclasses import asdict, is_dataclass
from datetime import datetime
from enum import Enum
from typing import IO, Any

import yaml

from .models import ConfigValidationReport, MetricValidationResult


def _validation_serializer(obj: Any) -> Any:
    """Helper for serializing Enums and Datetimes."""
    if isinstance(obj, Enum):
        return obj.value
    if isinstance(obj, datetime):
        return obj.isoformat()
    if is_dataclass(obj) and not isinstance(obj, type):
        return asdict(obj)
    return str(obj)


class ValidationFormatter(ABC):
    """Abstract base class for validation result formatters."""

    @abstractmethod
    def write(self, result: ConfigValidationReport, stream: IO[str]) -> None:
        """Write the validation result to the stream in the specific format."""
        pass


class JsonFormatter(ValidationFormatter):
    """Formats validation results as JSON."""

    def __init__(self, indent: int = 2):
        self.indent = indent

    def write(self, result: ConfigValidationReport, stream: IO[str]) -> None:
        # Convert to dict first using asdict logic, but we need custom encoder for leaves
        # Actually simplest is to recursively convert to dict with serializer helper
        # But json.dump default=... works well.
        json.dump(result, stream, default=_validation_serializer, indent=self.indent)
        stream.write("\n")


class YamlFormatter(ValidationFormatter):
    """Formats validation results as YAML."""

    def write(self, result: ConfigValidationReport, stream: IO[str]) -> None:
        # We need to convert to primitives first because PyYAML
        # doesn't handle dataclasses or Enums automatically in a clean way
        # without custom representers.

        primitives = json.loads(json.dumps(result, default=_validation_serializer))

        yaml.dump(primitives, stream, sort_keys=False)


import xml.etree.ElementTree as ET


class JunitFormatter(ValidationFormatter):
    """Formats validation results as JUnit XML."""

    def write(self, result: ConfigValidationReport, stream: IO[str]) -> None:
        testsuites = ET.Element("testsuites")
        testsuites.set("name", "HeldToSpec Validation")
        testsuites.set("timestamp", result.timestamp.isoformat())
        if result.summary:
            testsuites.set("tests", str(result.summary.total_metrics))
            testsuites.set("failures", str(result.summary.failed))
            testsuites.set("errors", str(result.summary.error))
            testsuites.set("time", str(result.summary.duration_seconds))

        # Group metrics by source
        metrics_by_source: dict[str, list[MetricValidationResult]] = {}
        for m in result.metrics:
            if m.source not in metrics_by_source:
                metrics_by_source[m.source] = []
            metrics_by_source[m.source].append(m)

        for source, metrics in metrics_by_source.items():
            ts = ET.SubElement(testsuites, "testsuite")
            ts.set("name", source)
            ts.set("tests", str(len(metrics)))

            # Simple aggregation for time/failures
            failures = sum(1 for m in metrics if m.status == "failed")
            errors = sum(1 for m in metrics if m.status == "error")
            duration = sum(m.duration_ms for m in metrics) / 1000.0

            ts.set("failures", str(failures))
            ts.set("errors", str(errors))
            ts.set("time", f"{duration:.3f}")

            for m in metrics:
                tc = ET.SubElement(ts, "testcase")
                tc.set("name", m.name)
                tc.set("classname", f"{source}.{m.name}")
                tc.set("time", f"{m.duration_ms / 1000.0:.3f}")

                if m.status == "failed":
                    failure = ET.SubElement(tc, "failure")
                    msg = m.message
                    if not msg and m.issue:
                        msg = m.issue.message
                    if not msg:
                        msg = "Metric failed"

                    failure.set("message", msg)
                    failure.set("type", "AssertionError")

                    text_parts = [f"Source: {source}", f"Metric: {m.name}"]
                    if m.expected:
                        text_parts.append(f"Expected: {m.expected}")
                    if m.actual is not None:
                        text_parts.append(f"Actual: {m.actual}")
                    if m.issue:
                        text_parts.append(f"Code: {m.issue.code}")

                    failure.text = "\n".join(text_parts)

                elif m.status == "error":
                    error = ET.SubElement(tc, "error")
                    msg = m.message or "Metric execution error"
                    error.set("message", msg)
                    if m.issue:
                        error.set("type", str(m.issue.code))
                        error.text = (
                            f"Error Code: {m.issue.code}\nMessage: {m.issue.message}"
                        )

                elif m.status == "skipped":
                    ET.SubElement(tc, "skipped")

        tree = ET.ElementTree(testsuites)
        if hasattr(ET, "indent"):
            ET.indent(tree, space="  ", level=0)

        # ElementTree.write writes bytes if encoding is NOT unicode
        # But our stream is IO[str]. So we must use encoding="unicode".
        tree.write(stream, encoding="unicode", xml_declaration=True)
