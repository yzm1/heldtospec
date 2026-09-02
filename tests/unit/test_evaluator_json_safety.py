"""Metric output must serialise to valid JSON.

`json.dumps` emits bare `Infinity`/`NaN` for non-finite floats. Python's own
`json.loads` accepts those tokens, so a round-trip inside Python looked fine -
but they are not valid JSON per RFC 8259, and every other consumer (JavaScript
`JSON.parse`, jq, Go, Postgres) rejects them.

This is reachable: metrics legitimately produce `inf`, e.g. an anomaly score
against a constant baseline. `details` was worse than `value` - it skipped
serialisation altogether and reached the output writers as a raw dict, so the
`details` field of a written .json file was a string no standard parser could
read, even though the surrounding file parsed fine.
"""

import json

import pytest

from heldtospec.evaluator import _process_metric_result, _serialize_metric_value
from heldtospec.metric_result import MetricResult


def _reject_constants(_c):
    raise ValueError("non-standard JSON constant")


def _assert_strict_json(text: str) -> None:
    """Parse with non-standard constants rejected, as other languages do."""
    json.loads(text, parse_constant=_reject_constants)


@pytest.mark.parametrize(
    "value",
    [
        {"score": float("inf")},
        {"score": float("-inf")},
        {"r": float("nan")},
        [1, float("inf")],
        {"nested": {"deep": [float("nan"), 2]}},
    ],
)
def test_non_finite_floats_serialise_to_valid_json(value):
    _assert_strict_json(_serialize_metric_value("m", "t", value))


def test_sign_and_magnitude_are_preserved():
    """Don't silently drop the value - a reader should still see what it was."""
    out = _serialize_metric_value("m", "t", {"pos": float("inf"), "neg": float("-inf")})
    parsed = json.loads(out)
    assert parsed["pos"] == "Infinity"
    assert parsed["neg"] == "-Infinity"


def test_ordinary_values_are_unchanged():
    out = _serialize_metric_value("m", "t", {"ok": 1.5, "n": [1, 2], "s": "x"})
    assert json.loads(out) == {"ok": 1.5, "n": [1, 2], "s": "x"}


def test_scalars_pass_through_untouched():
    for v in (1, 1.5, "s", True, None):
        assert _serialize_metric_value("m", "t", v) == v


def test_details_are_sanitised_too():
    """details skipped serialisation entirely and reached the writers raw."""
    out = _process_metric_result(
        "m", "t", MetricResult(value=1.0, details={"ratio": float("inf")})
    )
    # Must be dumpable with non-finite floats disallowed.
    json.dumps(out["details"], allow_nan=False)


def test_error_results_still_use_the_ERROR_prefix():
    """The 'ERROR:' convention is load-bearing - other code greps for it."""
    out = _process_metric_result("m", "t", MetricResult(value=None, error="boom"))
    assert str(out["value"]).startswith("ERROR:")
    assert out["error"] == "boom"
