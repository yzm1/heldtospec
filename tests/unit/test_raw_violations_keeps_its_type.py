"""`ValidationResult` carries violations twice, in two shapes, on purpose.

`violations` is the public field and holds plain dicts, which is what
docs/ORCHESTRATORS.md tells callers to iterate. `_raw_violations` keeps the
`ThresholdViolation` objects, because `convert_to_report` needs attributes the
dicts do not have.

`_raw_violations` was annotated `list[Any]`, and the CLI cast it to
`list[ThresholdViolation]` on the way in -- a cast that could not fail, over a
field the type checker knew nothing about. Passing the public `violations`
instead type-checked cleanly and raised

    AttributeError: 'dict' object has no attribute 'metric'

at runtime. With the field annotated, the same mistake is a type error, and
the cast is gone because there is nothing left to assert.
"""

from __future__ import annotations

import pytest

import heldtospec
from heldtospec.evaluator import ThresholdViolation


@pytest.fixture
def result(tmp_path):
    data = tmp_path / "d.csv"
    data.write_text("a\n1\n2\n")
    config = tmp_path / "c.yaml"
    config.write_text(
        f"sources: [{{name: s, files: [{{alias: m, path: {data}}}]}}]\n"
        "validate:\n"
        "  - name: t\n"
        "    dataset: s\n"
        "    scope: table\n"
        "    checks: [row_count]\n"
        "    thresholds: {row_count: {min: 999}}\n"
    )
    return heldtospec.validate(str(config))


def test_the_run_actually_produced_a_violation(result):
    """Otherwise everything below is vacuously true."""
    assert not result.passed
    assert len(result.violations) == 1


def test_the_public_field_holds_dicts(result):
    """What ORCHESTRATORS.md tells callers to iterate."""
    assert all(isinstance(item, dict) for item in result.violations)
    assert result.violations[0]["metric"] == "row_count"


def test_the_private_field_holds_the_objects(result):
    """What `convert_to_report` needs, and what the annotation now promises."""
    assert result._raw_violations
    assert all(
        isinstance(item, ThresholdViolation) for item in result._raw_violations
    ), [type(item).__name__ for item in result._raw_violations]
    assert result._raw_violations[0].metric == "row_count"


def test_the_two_describe_the_same_violations(result):
    """Two shapes of one fact must not drift apart."""
    assert len(result.violations) == len(result._raw_violations)
    for as_dict, as_object in zip(
        result.violations, result._raw_violations, strict=True
    ):
        assert as_dict["metric"] == as_object.metric
        assert as_dict["threshold"] == as_object.threshold
        assert as_dict["value"] == as_object.value


def test_the_converter_accepts_the_objects_and_rejects_the_dicts(result):
    """The runtime half of what the annotation now states.

    A type error is the better failure, but nothing stops a caller without a
    type checker, so the boundary is asserted here too.
    """
    from heldtospec.validation.converter import convert_to_report

    report = convert_to_report(
        result.results, result._raw_violations, result.exit_code, result.config
    )
    assert report.summary.failed == 1

    with pytest.raises(AttributeError):
        convert_to_report(
            result.results, result.violations, result.exit_code, result.config
        )
