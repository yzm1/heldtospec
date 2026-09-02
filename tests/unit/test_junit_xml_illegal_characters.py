"""A control character in a column name must not destroy the JUnit report.

XML 1.0 can carry only tab, newline and carriage return from the control range;
the rest cannot be represented at all, not even escaped.
`ElementTree.tostring` does not validate, so such a character serialised
cleanly and then broke the pretty-printer two lines later:

    xml.parsers.expat.ExpatError: not well-formed (invalid token):
    line 1, column 116

The report was lost entirely, and the error named a byte offset rather than the
column at fault. A CI job whose failure report *is* that XML then has nothing to
read - the same consequence recorded against the outputs skipped by a
propagating error earlier in this audit.

Found by sweeping the JUnit writer with hostile names rather than by reading it:
`<script>`, `a & b`, quotes, apostrophes, `]]>` and an emoji all survive
correctly; only the control characters did not.
"""

import xml.etree.ElementTree as ET
from types import SimpleNamespace
from unittest.mock import patch

import polars as pl
import pytest

import heldtospec.output  # noqa: F401 - registers the built-in outputs
from heldtospec.api import ValidationResult
from heldtospec.output.junit import (
    _append_sampling_properties,
    _result_testcase,
    _success_prefix,
    _violation_message,
)
from heldtospec.output.registry import output_registry

# XML-illegal, and the two from the same range that are legal.
ILLEGAL = [0x00, 0x01, 0x08, 0x0B, 0x0C, 0x1F, 0x7F]
LEGAL = [0x09, 0x0A]


def _write(tmp_path, column: str):
    target = tmp_path / "report.xml"
    result = ValidationResult(
        results=pl.DataFrame(
            {"task_name": ["t"], "metric": ["m"], "column": [column], "value": [1.0]}
        ),
        violations=[],
        exit_code=1,
    )
    output_registry.get("junit")().write(result, {"path": str(target)})
    return target


@pytest.mark.parametrize("codepoint", ILLEGAL)
def test_an_illegal_control_character_still_produces_parseable_xml(tmp_path, codepoint):
    target = _write(tmp_path, f"x{chr(codepoint)}y")
    ET.parse(target)  # must not raise


@pytest.mark.parametrize("codepoint", ILLEGAL)
def test_the_offending_character_is_visible_rather_than_dropped(tmp_path, codepoint):
    """Silently deleting it would hide which column is malformed, which is the
    thing a reader most needs to know."""
    target = _write(tmp_path, f"x{chr(codepoint)}y")
    name = next(ET.parse(target).getroot().iter("testcase")).get("name")
    assert f"\\x{codepoint:02x}" in name


@pytest.mark.parametrize("codepoint", LEGAL)
def test_legal_control_characters_are_left_alone(tmp_path, codepoint):
    """Guard against over-escaping: tab and newline are legal XML content, so
    `_xml_safe` must not strip them the way it strips the illegal ones.

    Asserted on `_xml_safe` rather than on an XML round-trip, because a literal
    tab or newline in an *attribute value* does not survive parsing and is not
    supposed to: XML 1.0 §3.3.3 (attribute-value normalisation) requires a
    processor to replace #x9, #xA and #xD with a space unless they arrive as
    character references.

    Whether they arrive as character references is a serialiser detail that
    changed under us. On Python 3.13 `ElementTree` writes `x&#09;y` and the tab
    round-trips; on 3.10 it writes a literal tab and the parser normalises it to
    a space. The original version of this test asserted the round-trip and so
    passed on 3.13 and failed on 3.10 and 3.11 - both supported versions - which
    is how it reached CI. The guarantee finding 437 actually established is that
    the report still parses and the character is not silently dropped by our own
    sanitiser, and that holds on every supported version.
    """
    from heldtospec.output.junit import _xml_safe

    assert _xml_safe(f"x{chr(codepoint)}y") == f"x{chr(codepoint)}y"

    # And the report is still valid XML with the column named in it.
    target = _write(tmp_path, f"x{chr(codepoint)}y")
    name = next(ET.parse(target).getroot().iter("testcase")).get("name")
    assert name is not None and "x" in name and "y" in name


@pytest.mark.parametrize(
    "hostile", ["<script>", "a & b", '"quoted"', "it's", "]]>", "emoji🙂", "café"]
)
def test_ordinary_hostile_names_were_already_safe(tmp_path, hostile):
    """These pass without the fix too - pinned so a future change to the
    escaping cannot quietly break what XML already handled."""
    target = _write(tmp_path, hostile)
    ET.parse(target)


def test_sampling_metadata_is_expressed_as_junit_properties():
    result = ValidationResult.from_pipeline(
        pl.DataFrame(),
        0,
        metadata={
            "sampling": {
                "run": {"strategy": "random", "size": 10, "seed": 7},
                "sources": {"orders": {"strategy": "head", "size": 5}},
            }
        },
    )
    suite = ET.Element("testsuite")

    _append_sampling_properties(suite, result)

    properties = {
        item.get("name"): item.get("value") for item in suite.iter("property")
    }
    assert properties == {
        "heldtospec.sampled": "true",
        "heldtospec.sampling.run": "random, 10 rows, seed 7",
        "heldtospec.sampling.source.orders": "head, 5 rows",
    }


def test_violation_messages_keep_custom_context_and_missing_metrics_are_skipped():
    violation = {
        "metric": "count",
        "column": None,
        "value": 5,
        "threshold_type": "max",
        "threshold": 3,
        "message": "expected at most three",
    }
    assert _violation_message(violation).endswith(" - expected at most three")
    assert _result_testcase({"value": 1}, {}) is None


def test_success_prefix_falls_back_for_ascii_only_terminals():
    with patch(
        "heldtospec.output.junit.console",
        SimpleNamespace(file=SimpleNamespace(encoding="ascii")),
    ):
        assert _success_prefix() == ""
