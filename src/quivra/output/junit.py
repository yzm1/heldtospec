import xml.dom.minidom
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from rich.console import Console

from .base import OutputTarget
from .registry import register_output

console = Console()


@register_output("junit")
class JunitOutput(OutputTarget):
    """Output validation results in JUnit XML format.

    This allows integration with CI/CD systems like Jenkins, GitLab CI, and GitHub Actions
    to visualize validation results as tests.
    """

    def write(self, result: Any, config: dict[str, Any]) -> None:
        """Write results to a JUnit XML file."""
        df = result.results
        violations = result.violations
        output_path = config.get("path")

        if not output_path:
            raise ValueError("JUnit output requires 'path' in config")

        testsuites = ET.Element("testsuites")
        testsuite = ET.Element("testsuite", name="quivra-validation")
        testsuites.append(testsuite)

        tests_count = 0
        failures_count = 0
        errors_count = 0

        # Create a lookup for violations
        # Key: (metric, column) -> list of violations
        violation_lookup: dict[tuple[str, str | None], list[dict[str, Any]]] = {}
        for v in violations:
            key = (v["metric"], v["column"])
            if key not in violation_lookup:
                violation_lookup[key] = []
            violation_lookup[key].append(v)

        # Helper to treat "None" column same as None object
        def get_col(row_col: Any) -> str | None:
            if row_col is None:
                return None
            return str(row_col)

        for row in df.iter_rows(named=True):
            metric = row.get("metric")
            if not metric:
                continue

            column = get_col(row.get("column"))
            value = row.get("value")

            # Sanitized name for testcase
            classname = f"quivra.{metric}"
            name = f"{metric}"
            if column:
                name += f"[{column}]"
                classname += f".{column}"

            testcase = ET.Element("testcase", classname=classname, name=name)

            # Check for errors in value (captured runtime errors)
            if isinstance(value, str) and value.startswith("ERROR:"):
                errors_count += 1
                error_elem = ET.Element("error", message=str(value))
                testcase.append(error_elem)
            else:
                # Check for violations
                key = (metric, column)
                row_violations = violation_lookup.get(key)

                if row_violations:
                    failures_count += 1
                    for v in row_violations:
                        msg = f"Value {v['value']} violated {v['threshold_type']} threshold {v['threshold']}"
                        failure_elem = ET.Element("failure", message=msg)
                        testcase.append(failure_elem)

            testsuite.append(testcase)
            tests_count += 1

        testsuite.set("tests", str(tests_count))
        testsuite.set("failures", str(failures_count))
        testsuite.set("errors", str(errors_count))
        # Time could be added if we tracked execution time per metric, but we don't right now.

        xml_str = ET.tostring(testsuites, encoding="utf-8")

        # Pretty print using minidom
        reparsed = xml.dom.minidom.parseString(xml_str)
        pretty_xml = reparsed.toprettyxml(indent="  ")

        p = Path(output_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(pretty_xml)
        console.print(f"[green]✓ JUnit results written to {output_path}[/green]")
