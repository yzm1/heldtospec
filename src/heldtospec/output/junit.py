import re
import xml.dom.minidom
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.text import Text

from ..api import ValidationResult
from ..validation.thresholds import describe_violation
from .base import OutputTarget, create_with_mode, resolve_file_mode
from .registry import register_output

console = Console()


# XML 1.0 permits only tab, newline and carriage return from the control range;
# the rest cannot be represented at all, not even escaped.
# `ElementTree.tostring` does not validate, so a control character in a column
# name serialised cleanly and then broke the pretty-printer two lines later:
#
#   xml.parsers.expat.ExpatError: not well-formed (invalid token): line 1,
#   column 116
#
# The whole JUnit report was lost, with an error naming a byte offset rather
# than the column at fault - and a CI job whose failure report *is* that XML
# then has nothing to read. Replacing the character keeps the report readable
# and the offending name recognisable, which is what pytest's own JUnit writer
# does for the same reason.
_XML_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _xml_safe(text: str) -> str:
    """Text XML 1.0 can carry, with illegal control characters made visible."""
    return _XML_ILLEGAL.sub(lambda m: f"\\x{ord(m.group()):02x}", text)


def _append_sampling_properties(
    testsuite: ET.Element, result: ValidationResult
) -> None:
    sampling = (getattr(result, "metadata", None) or {}).get("sampling")
    if not sampling:
        return

    properties = ET.SubElement(testsuite, "properties")
    run = sampling.get("run") or {}
    ET.SubElement(properties, "property", name="heldtospec.sampled", value="true")
    if run:
        ET.SubElement(
            properties,
            "property",
            name="heldtospec.sampling.run",
            value=_xml_safe(
                f"{run.get('strategy')}, {run.get('size')} rows, seed {run.get('seed')}"
            ),
        )
    for source, spec in sorted((sampling.get("sources") or {}).items()):
        ET.SubElement(
            properties,
            "property",
            name=_xml_safe(f"heldtospec.sampling.source.{source}"),
            value=_xml_safe(f"{spec.get('strategy')}, {spec.get('size')} rows"),
        )


def _index_violations(
    violations: list[dict[str, Any]],
) -> dict[tuple[str, str | None], list[dict[str, Any]]]:
    indexed: dict[tuple[str, str | None], list[dict[str, Any]]] = {}
    for violation in violations:
        key = (violation["metric"], violation["column"])
        indexed.setdefault(key, []).append(violation)
    return indexed


def _violation_message(violation: dict[str, Any]) -> str:
    threshold_type = violation["threshold_type"]
    if threshold_type not in ("max", "min", "eq"):
        return describe_violation(violation)

    message = (
        f"Value {violation['value']} violated {threshold_type} threshold "
        f"{violation['threshold']}"
    )
    if violation.get("message"):
        message += f" - {violation['message']}"
    return message


def _duration_seconds(row: dict[str, Any]) -> float | None:
    """The row's measured duration in seconds, or None if it has none."""
    raw = row.get("duration_ms")
    if raw is None:
        return None
    try:
        return float(raw) / 1000.0
    except (TypeError, ValueError):  # pragma: no cover - non-numeric duration
        return None


def _result_testcase(
    row: dict[str, Any],
    violations: dict[tuple[str, str | None], list[dict[str, Any]]],
) -> tuple[ET.Element, bool, bool] | None:
    metric = row.get("metric")
    if not metric:
        return None

    column_value = row.get("column")
    column = None if column_value is None else str(column_value)
    name = str(metric)
    classname = f"heldtospec.{metric}"
    if column:
        name += f"[{column}]"
        classname += f".{column}"
    testcase = ET.Element(
        "testcase", classname=_xml_safe(classname), name=_xml_safe(name)
    )
    # `time` is what Jenkins, GitLab and the GitHub test reporters display as
    # a test's duration. The pipeline already measures it per metric and puts
    # it in the frame; it was simply never written here, so every case showed
    # as instantaneous. Omitted rather than zeroed when the column is absent:
    # a missing attribute means "not measured", and `0.000` is a measurement.
    seconds = _duration_seconds(row)
    if seconds is not None:
        testcase.set("time", f"{seconds:.3f}")

    value = row.get("value")
    error_text = row.get("error")
    if error_text is None and isinstance(value, str) and value.startswith("ERROR:"):
        error_text = value
    if error_text:
        ET.SubElement(testcase, "error", message=_xml_safe(str(error_text)))
        return testcase, False, True

    row_violations = violations.get((str(metric), column), [])
    for violation in row_violations:
        ET.SubElement(
            testcase,
            "failure",
            message=_xml_safe(_violation_message(violation)),
        )
    return testcase, bool(row_violations), False


def _success_prefix() -> str:
    tick = "\u2713 "
    try:
        tick.encode(getattr(console.file, "encoding", None) or "utf-8")
    except (UnicodeEncodeError, LookupError):
        return ""
    return tick


@register_output("junit")
class JunitOutput(OutputTarget):
    """Output validation results in JUnit XML format.

    This allows integration with CI/CD systems like Jenkins, GitLab CI, and GitHub Actions
    to visualize validation results as tests.
    """

    def write(self, result: ValidationResult, config: dict[str, Any]) -> None:
        """Write results to a JUnit XML file."""
        output_path = config.get("path")
        if not output_path:
            raise ValueError("JUnit output requires 'path' in config")

        testsuites = ET.Element("testsuites")
        testsuite = ET.SubElement(testsuites, "testsuite", name="heldtospec-validation")
        _append_sampling_properties(testsuite, result)

        tests_count = 0
        failures_count = 0
        errors_count = 0
        measured_seconds = 0.0
        any_measured = False
        violations = _index_violations(result.violations)
        for row in result.results.iter_rows(named=True):
            rendered = _result_testcase(row, violations)
            if rendered is None:
                continue
            testcase, failed, errored = rendered
            testsuite.append(testcase)
            tests_count += 1
            failures_count += int(failed)
            errors_count += int(errored)
            seconds = _duration_seconds(row)
            if seconds is not None:
                measured_seconds += seconds
                any_measured = True

        if any_measured:
            testsuite.set("time", f"{measured_seconds:.3f}")
        testsuite.set("tests", str(tests_count))
        testsuite.set("failures", str(failures_count))
        testsuite.set("errors", str(errors_count))
        xml_str = ET.tostring(testsuites, encoding="utf-8")
        # `xml_str` is what ET.tostring produced on the line above, not input
        # from anywhere: this pretty-prints our own serialization, so there is
        # no external document to attack with. Bandit parses everything after
        # `nosec` as test ids, so the reason cannot live on that line.
        reparsed = xml.dom.minidom.parseString(xml_str)  # nosec B318
        pretty_xml = reparsed.toprettyxml(indent="  ")

        p = Path(output_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        create_with_mode(p, resolve_file_mode(config))
        p.write_text(pretty_xml, encoding="utf-8")
        console.print(
            Text(
                f"{_success_prefix()}JUnit results written to {output_path}",
                style="green",
            )
        )
