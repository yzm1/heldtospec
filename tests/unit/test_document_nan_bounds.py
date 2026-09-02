"""A NaN in a document must not satisfy `min` and `max`.

`_evaluate_check` guarded its bounds with `not _is_number(value) or value <
check.min`. NaN is a float, so it passed `_is_number`, and every comparison
against NaN is False - so neither bound recorded a failure and the check passed:

    {"score": NaN}  with  min: 0, max: 100   ->  PASSED

This is the same defect as finding 399, reached through a different door. The
systemic guard added there lives in `validation/thresholds.py`, and
`document.py` never calls it - it compares values itself and constructs
`ThresholdViolation` directly. A fix in one path does not protect the other.

The route in is real rather than hypothetical: `json.load` accepts the bare
tokens `NaN`, `Infinity` and `-Infinity` by default, and YAML accepts `.nan`.
"""

import math

import pytest

from heldtospec.config.models import DocumentCheck, DocumentValidation
from heldtospec.document import _evaluate_check, load_document, validate_document
from heldtospec.results import ExecutionStatus


@pytest.fixture
def nan_json(tmp_path):
    path = tmp_path / "doc.json"
    path.write_text('{"score": NaN, "inf": Infinity, "neg": -Infinity, "ok": 42}')
    return str(path)


def test_json_really_does_parse_bare_nan(nan_json):
    """Pins the premise. If `json.load` ever stops accepting these tokens the
    finding is moot and this test says so first."""
    document = load_document(nan_json)
    assert math.isnan(document["score"])
    assert math.isinf(document["inf"])


def test_yaml_really_does_parse_dot_nan(tmp_path):
    path = tmp_path / "doc.yaml"
    path.write_text("score: .nan\n")
    assert math.isnan(load_document(str(path))["score"])


@pytest.mark.parametrize(
    "assertion",
    [{"min": 0}, {"max": 100}, {"min": 0, "max": 100}],
    ids=["min", "max", "both"],
)
def test_nan_fails_every_bound(nan_json, assertion):
    document = load_document(nan_json)
    outcome = _evaluate_check(document, DocumentCheck(path="$.score", **assertion))
    assert not outcome.passed, "NaN satisfied a numeric bound"
    assert outcome.failures


def test_the_failure_message_names_the_observed_value(nan_json):
    document = load_document(nan_json)
    outcome = _evaluate_check(document, DocumentCheck(path="$.score", min=0))
    assert "nan" in outcome.failures[0]


class TestInfinityIsDeliberatelyStillComparable:
    """Guard against over-fixing: infinity orders correctly and must keep doing
    so - it is a real value, not an absent one."""

    def test_infinity_satisfies_a_minimum(self, nan_json):
        document = load_document(nan_json)
        assert _evaluate_check(document, DocumentCheck(path="$.inf", min=0)).passed

    def test_infinity_fails_a_maximum(self, nan_json):
        document = load_document(nan_json)
        assert not _evaluate_check(
            document, DocumentCheck(path="$.inf", max=100)
        ).passed

    def test_negative_infinity_fails_a_minimum(self, nan_json):
        document = load_document(nan_json)
        assert not _evaluate_check(document, DocumentCheck(path="$.neg", min=0)).passed


def test_ordinary_numbers_are_unaffected(nan_json):
    document = load_document(nan_json)
    assert _evaluate_check(document, DocumentCheck(path="$.ok", min=0, max=100)).passed
    assert not _evaluate_check(document, DocumentCheck(path="$.ok", max=10)).passed


def test_type_number_still_recognises_nan_as_a_float(nan_json):
    """Deliberate: NaN *is* a float. Only the ordering comparisons changed."""
    document = load_document(nan_json)
    assert _evaluate_check(
        document, DocumentCheck(path="$.score", type="number")
    ).passed


def test_the_task_level_result_reports_the_failure(nan_json):
    """End to end: a NaN document must fail the task, not pass it silently."""
    result = validate_document(
        DocumentValidation(
            name="t",
            source=nan_json,
            checks=[DocumentCheck(path="$.score", min=0, max=100)],
        )
    )
    assert result.status is ExecutionStatus.FAILURE
    assert result.violations
    assert result.records[0]["value"] == 0.0
