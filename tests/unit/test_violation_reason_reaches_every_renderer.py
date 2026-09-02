"""A validator's explanation must survive to whatever renders the violation.

`ThresholdViolation.message` carries the reason a pluggable validator failed.
`api._violation_to_dict` - the single normalization point every output sees -
built its dict from five fields and dropped it, so the text sat intact on the
internal object while json, junit, Slack, Teams and email all rendered the
failure without it.

For an ordinary numeric violation the loss is small: `25.0 exceeds max 10.0`
says enough. For a validator failing over a non-numeric value (finding 445) it
is total - `threshold_type` is then the validator's own name and `threshold` is
the value again, so junit reported schema drift as

    Value drift violated drift_detected threshold drift

the value, the name, and the value again.

The renderers had a second assumption: that `threshold_type` is always "max",
"min" or "eq". `cli/errors.py` chose between "↑ exceeds" and "↓ below" on
`== "max"`, so *anything* else printed as "below" - including "eq", and now a
validator's name. A violation that says "below" about something that was never a
lower bound is worse than one that says nothing.
"""

import polars as pl
import pytest

from heldtospec.api import ValidationResult
from heldtospec.errors import ExitCode
from heldtospec.validation.thresholds import ThresholdViolation, describe_violation

REASON = "schema drift detected: column `amount` removed"


def _validator_violation():
    return ThresholdViolation(
        metric="schema_drift",
        column="amount",
        value="drift: column removed",
        threshold_type="drift_detected",
        threshold="drift: column removed",
        message=REASON,
    )


def _numeric_violation():
    return ThresholdViolation(
        metric="column_null_percentage",
        column="amount",
        value=25.0,
        threshold_type="max",
        threshold=10.0,
    )


def _result(violation):
    # junit matches violations to result rows on (metric, column), so the frame
    # has to name the same metric as the violation - otherwise no failure
    # element is emitted at all and an assertion about its text passes or fails
    # for the wrong reason.
    return ValidationResult.from_pipeline(
        results=pl.DataFrame(
            {
                "metric": [violation.metric],
                "column": [violation.column],
                "value": [str(violation.value)],
                "passed": [False],
            }
        ),
        violations=[violation],
        exit_code=ExitCode.THRESHOLD_VIOLATION,
    )


def test_the_reason_survives_normalization():
    assert _result(_validator_violation()).violations[0]["message"] == REASON


def test_the_key_is_always_present_so_the_shape_does_not_vary():
    """`None` for an ordinary threshold violation rather than an absent key -
    a dict whose keys depend on its contents is awkward for every consumer."""
    assert _result(_numeric_violation()).violations[0]["message"] is None


def test_the_documented_five_keys_are_untouched():
    """LIBRARY_USAGE.md documents `metric`, `column`, `value`, `threshold_type`
    and `threshold`. `message` is additive; removing any of these is not."""
    keys = set(_result(_numeric_violation()).violations[0])
    assert {"metric", "column", "value", "threshold_type", "threshold"} <= keys


def test_junit_reports_the_reason():
    import tempfile
    from pathlib import Path

    from heldtospec.output.junit import JunitOutput

    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "r.xml"
        JunitOutput().write(_result(_validator_violation()), {"path": str(target)})
        xml = target.read_text(encoding="utf-8")
    assert REASON in xml
    assert "violated drift_detected threshold" not in xml


def test_the_cli_does_not_call_a_validator_failure_a_lower_bound():
    from heldtospec.cli.errors import format_threshold_violation

    rendered = format_threshold_violation(_validator_violation()).plain
    assert "below" not in rendered
    assert REASON in rendered


@pytest.mark.parametrize(
    "kind,expected",
    [("max", "exceeds"), ("min", "below"), ("eq", "!=")],
)
def test_numeric_violations_read_exactly_as_before(kind, expected):
    violation = ThresholdViolation("m", "c", 5.0, kind, 3.0)
    assert expected in describe_violation(violation)


def test_describe_accepts_both_the_object_and_the_dict():
    """Outputs see the normalized dict; the CLI sees the dataclass. A describer
    that handled only one of them would silently skip half the renderers."""
    violation = _validator_violation()
    as_dict = _result(violation).violations[0]
    assert describe_violation(violation) == describe_violation(as_dict)


@pytest.mark.parametrize("output_name", ["slack", "teams"])
def test_the_chat_outputs_include_the_reason(output_name):
    from heldtospec.output.registry import output_registry

    target = output_registry.get(output_name)()
    builder = getattr(target, "_build_message", None) or getattr(
        target, "_build_card", None
    )
    if builder is None:
        pytest.skip(f"{output_name} exposes no message builder to inspect")
    payload = str(builder(_result(_validator_violation()), {}))
    assert REASON in payload


def test_the_email_bodies_include_the_reason():
    from heldtospec.output.registry import output_registry

    email = output_registry.get("email")()
    result = _result(_validator_violation())
    bodies = []
    for name in ("_build_text_body", "_build_html_body"):
        builder = getattr(email, name, None)
        if builder is not None:
            bodies.append(builder(result, {}))
    assert bodies, "email exposes neither body builder"
    for body in bodies:
        assert REASON in body


def test_junit_keeps_its_historical_wording_for_numeric_bounds():
    """CI systems parse this string. Adding the reason must not reword the
    ordinary case - my first attempt at this fix did exactly that, replacing
    `Value 12.5 violated max threshold 5.0` with a new phrasing, and an existing
    test caught it."""
    import tempfile
    from pathlib import Path

    from heldtospec.output.junit import JunitOutput

    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "r.xml"
        JunitOutput().write(_result(_numeric_violation()), {"path": str(target)})
        xml = target.read_text(encoding="utf-8")
    assert "Value 25.0 violated max threshold 10.0" in xml


class TestBothNormalizationPathsAgree:
    """`_violation_to_dict` has two branches - an object, and a Mapping that
    passes through. My first fix for finding 447 added `message` to the object
    branch only, so the "always present" guarantee held for one path and not the
    other, and a consumer following LIBRARY_USAGE.md with `violation["message"]`
    would have raised KeyError on the second.

    A guarantee that holds on one of two branches is not a guarantee.
    """

    def test_a_dict_violation_gains_the_key(self):
        from heldtospec.api import _violation_to_dict

        normalized = _violation_to_dict(
            {
                "metric": "m",
                "column": "c",
                "value": 1.0,
                "threshold_type": "max",
                "threshold": 0.0,
            }
        )
        assert normalized["message"] is None

    def test_a_dict_that_already_has_one_keeps_it(self):
        from heldtospec.api import _violation_to_dict

        assert _violation_to_dict({"metric": "m", "message": "kept"})["message"] == (
            "kept"
        )

    def test_the_two_branches_produce_the_same_keys(self):
        """Derived by running both branches over the same violation rather than
        by listing the keys twice - a list written once and compared to itself
        proves nothing."""
        from heldtospec.api import _violation_to_dict

        violation = _numeric_violation()
        from_object = _violation_to_dict(violation)
        from_mapping = _violation_to_dict(dict(from_object))
        assert set(from_object) == set(from_mapping)
        assert from_object == from_mapping
