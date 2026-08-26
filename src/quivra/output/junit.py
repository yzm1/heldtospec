import re
import xml.dom.minidom
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.text import Text

from ..api import ValidationResult
from ..validation.thresholds import describe_violation
from .base import OutputTarget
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


@register_output("junit")
class JunitOutput(OutputTarget):
    """Output validation results in JUnit XML format.

    This allows integration with CI/CD systems like Jenkins, GitLab CI, and GitHub Actions
    to visualize validation results as tests.
    """

    def write(self, result: ValidationResult, config: dict[str, Any]) -> None:
        """Write results to a JUnit XML file."""
        df = result.results
        violations = result.violations
        output_path = config.get("path")

        if not output_path:
            raise ValueError("JUnit output requires 'path' in config")

        testsuites = ET.Element("testsuites")
        testsuite = ET.Element("testsuite", name="quivra-validation")
        testsuites.append(testsuite)

        # Say when only part of the data was read. A sampled run produced XML
        # identical to a full one - `failures="0"`, and CI reports a green
        # build - with nothing to say the gate had seen 1% of the rows.
        #
        # Carried as <properties>, which is the standard JUnit mechanism for
        # suite metadata and is what CI parsers already know how to read. The
        # suite *name* would be more prominent in most CI interfaces, but
        # renaming it splits the historical trend a CI tool keys on, and a gate
        # that loses its history to gain a label is a poor trade.
        sampling = (getattr(result, "metadata", None) or {}).get("sampling")
        if sampling:
            properties = ET.SubElement(testsuite, "properties")
            run = sampling.get("run") or {}
            ET.SubElement(
                properties, "property", name="quivra.sampled", value="true"
            )
            if run:
                ET.SubElement(
                    properties,
                    "property",
                    name="quivra.sampling.run",
                    value=_xml_safe(
                        f"{run.get('strategy')}, {run.get('size')} rows, "
                        f"seed {run.get('seed')}"
                    ),
                )
            for source, spec in sorted((sampling.get("sources") or {}).items()):
                ET.SubElement(
                    properties,
                    "property",
                    name=_xml_safe(f"quivra.sampling.source.{source}"),
                    value=_xml_safe(
                        f"{spec.get('strategy')}, {spec.get('size')} rows"
                    ),
                )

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

            testcase = ET.Element(
                "testcase", classname=_xml_safe(classname), name=_xml_safe(name)
            )

            # Read the `error` field, and treat the "ERROR:" prefix on `value`
            # only as a fallback.
            #
            # Sniffing that prefix was the whole test. `_process_metric_result`
            # writes it for a failed *metric*, but a record built anywhere else
            # does not have it: a task skipped because its data source failed to
            # load is appended with `value` set to the raw message. So a run
            # where a source was missing produced
            #
            #   <testsuite tests="2" failures="0" errors="0">
            #     <testcase classname="quivra.DATASOURCE_ERROR" .../>
            #
            # - a green suite, with the data-source failure rendered as a
            # *passing* test. The record carried a populated `error` the whole
            # time; nothing looked at it.
            error_text = row.get("error")
            if error_text is None and isinstance(value, str) and value.startswith(
                "ERROR:"
            ):
                error_text = value
            if error_text:
                errors_count += 1
                error_elem = ET.Element("error", message=_xml_safe(str(error_text)))
                testcase.append(error_elem)
            else:
                # Check for violations
                key = (metric, column)
                row_violations = violation_lookup.get(key)

                if row_violations:
                    failures_count += 1
                    for v in row_violations:
                        # The historical wording is kept verbatim for the
                        # three numeric bounds: CI systems parse this string,
                        # and the reason for finding 447 was a missing reason,
                        # not a wording preference.
                        if v["threshold_type"] in ("max", "min", "eq"):
                            msg = (
                                f"Value {v['value']} violated "
                                f"{v['threshold_type']} threshold {v['threshold']}"
                            )
                        else:
                            # A pluggable validator's own name. `threshold` is
                            # then the value again, so the old phrasing read
                            # "Value drift violated drift_detected threshold
                            # drift" - the value, the name, and the value again.
                            msg = describe_violation(v)
                        if v.get("message") and v["threshold_type"] in (
                            "max",
                            "min",
                            "eq",
                        ):
                            msg += f" - {v['message']}"
                        failure_elem = ET.Element("failure", message=_xml_safe(msg))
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
        # `encoding="utf-8"` explicitly: the XML was serialised as UTF-8 above,
        # and `write_text` otherwise uses the platform's preferred encoding. A
        # column named `caf\u00e9_na\u00efve` under `LC_ALL=C` raised
        #
        #   UnicodeEncodeError: 'ascii' codec can't encode character '\xe9'
        #
        # *after* the whole document had been built. UTF-8 is what the file
        # claims to be either way.
        p.write_text(pretty_xml, encoding="utf-8")
        # `Text`, not an f-string inside markup: the path comes from config and
        # Rich parses `[...]` in any string it is given. A path containing
        # `[/green]` raised MarkupError here - after the file had already been
        # written, so the run failed on a success message. Sixth instance of
        # untrusted data reaching a markup parser (see IC-52).
        # Decide the message before printing, not after. The tick is decoration
        # and stdout may not be able to encode it: under `LC_ALL=C` this raised
        #
        #   UnicodeEncodeError: 'ascii' codec can't encode character '\u2713'
        #
        # *after* the file was written, failing a run whose output had already
        # succeeded. A try/except around the print does not help - Rich buffers,
        # so the first call returns cleanly and the *next* print flushes it and
        # raises. Asking the stream what it can encode is the only reliable
        # point to decide.
        tick = "\u2713 "
        try:
            tick.encode(getattr(console.file, "encoding", None) or "utf-8")
        except (UnicodeEncodeError, LookupError):
            tick = ""
        console.print(
            Text(f"{tick}JUnit results written to {output_path}", style="green")
        )
