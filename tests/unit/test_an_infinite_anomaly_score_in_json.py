"""An infinite anomaly score has to survive JSON, in both directions.

A flat baseline that moves at all scores `inf` -- the strongest signal any of
the three detectors produces. JSON has no infinity literal, and pydantic would
write `null`, which is indistinguishable from "not computed" and loses the
ordering exactly where the signal is strongest. So `AnomalyResult` serialises
an infinite score to a very large finite number instead, and consumers can
still sort by it.

`test_the_score_survives_json` covers the positive case through the detectors.
This covers the serialiser as a contract of the model, because the model is
the public surface: `AnomalyResult` is exported, a plugin can construct one,
and the field takes any float. Mutation found the negative branch undefended
-- flipping its sign made `-inf` serialise as `+1e308`, turning the most
extreme drop on record into the most extreme rise, silently, in the field a
dashboard sorts by.

The sentinel is referenced by name rather than written as `1e308`, so changing
the constant moves the assertions with it instead of failing them.

One survivor here is equivalent and stays: `value > 0` widened to `value >= 0`
behaves identically, because the comparison is reached only inside
`math.isinf(value)`, where `value` is `+inf` or `-inf` and never `0`.
"""

from __future__ import annotations

import json
import math

import pytest

from heldtospec.anomaly.models import (
    INFINITE_SCORE_SENTINEL,
    AnomalyResult,
    MetricIdentity,
)

IDENTITY = MetricIdentity(
    dataset="orders", check_name="volume", metric_name="row_count"
)


def _result(score: float) -> AnomalyResult:
    return AnomalyResult(
        identity=IDENTITY,
        is_anomaly=True,
        severity="high",
        score=score,
        current_value=0.0,
        algorithm="zscore",
        message="constant baseline",
    )


def _score_in_json(score: float):
    return json.loads(_result(score).model_dump_json())["score"]


def test_the_sentinel_is_finite_and_enormous():
    """Guard: the assertions below say nothing if it is not."""
    assert math.isfinite(INFINITE_SCORE_SENTINEL)
    assert INFINITE_SCORE_SENTINEL > 1e300


def test_a_rise_beyond_measure_serialises_to_the_sentinel():
    assert _score_in_json(float("inf")) == INFINITE_SCORE_SENTINEL


def test_a_fall_beyond_measure_keeps_its_sign():
    """The branch mutation left undefended. A metric that collapsed and one
    that exploded must not arrive at a consumer as the same number."""
    assert _score_in_json(float("-inf")) == -INFINITE_SCORE_SENTINEL


def test_the_two_infinities_stay_apart():
    assert _score_in_json(float("-inf")) < _score_in_json(float("inf"))


def test_ordering_survives_the_round_trip():
    """What the sentinel exists for: sorting by score still means something.

    A magnitude between the largest score a detector can compute and the
    sentinel would break this, which is why the sentinel is at the top of the
    float range rather than merely large.
    """
    scores = [float("-inf"), -1e10, -1.0, 0.0, 1.0, 1e10, float("inf")]

    assert [_score_in_json(s) for s in scores] == sorted(
        _score_in_json(s) for s in scores
    )


@pytest.mark.parametrize("score", [0.0, -1.0, 2.5, 1e100, -1e100])
def test_a_finite_score_passes_through_untouched(score: float):
    """Guard against over-reach: only infinity is rewritten."""
    assert _score_in_json(score) == score


def test_the_payload_holds_no_token_a_strict_reader_would_reject():
    """`Infinity` and `-Infinity` are Python's spelling, not JSON's; every
    strict reader rejects them, and `heldtospec watch --json` is read by
    strict readers.
    """

    def reject(token: str) -> None:
        raise AssertionError(f"non-standard JSON token {token!r}")

    for score in (float("inf"), float("-inf")):
        json.loads(_result(score).model_dump_json(), parse_constant=reject)


def test_a_nan_score_is_recorded_as_null():
    """Not rewritten, and deliberately so.

    No detector can produce it -- every division that yields a score is
    guarded against a zero denominator -- and pydantic already writes it as
    `null` rather than the non-standard `NaN` token, so the payload stays
    valid. Pinned because `null` is a real answer here ("no score"), and a
    future change that started emitting `NaN` would break every strict reader
    without failing anything else.
    """
    assert _score_in_json(float("nan")) is None
