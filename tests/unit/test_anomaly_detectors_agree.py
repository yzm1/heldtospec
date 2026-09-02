"""The three anomaly detectors, swept side by side.

`anomaly/detectors.py` is 334 lines implementing the three algorithms that
decide whether `heldtospec watch` raises an alert, and nothing imported it: 29.77%
of its statements were covered, with IQR and MAD almost untouched. Everything
asserted here was verified by hand against the module first; the point is to
stop it drifting, not to propose new behaviour.

The interesting case is a baseline with **no variance at all** - a metric that
has read 5.0 for thirty runs. That is the anomaly you most want to catch and
the one where every variance-based algorithm divides by zero. All three handle
it deliberately, reporting `is_anomaly=True` with a dedicated message, and none
of that was pinned.
"""

import json

import pytest

from heldtospec.anomaly.detectors import AnomalyDetector, get_detector
from heldtospec.anomaly.models import AnomalyConfig, Baseline, MetricIdentity

ALGORITHMS = ["zscore", "iqr", "mad"]

IDENTITY = MetricIdentity(dataset="d", check_name="c", metric_name="m", column="col")
VARIED = [float(v) for v in [10, 11, 9, 10, 12, 8, 10, 11, 9, 10] * 3]
CONSTANT = [5.0] * 30


def _baseline(detector, history):
    return Baseline(
        identity=IDENTITY,
        stats=detector.learn(history),
        recent_values=history[-10:],
    )


def _detect(algorithm, history, value, **config):
    detector = get_detector(algorithm)
    config.setdefault("min_samples", 3)
    return detector.detect(value, _baseline(detector, history), AnomalyConfig(**config))


def test_every_detector_class_is_reachable_by_name():
    """A detector nobody wired into `get_detector` is unreachable code.

    Derived from the subclasses rather than a list repeated here, so a fourth
    algorithm cannot be added and left undispatched.
    """
    reachable = {type(get_detector(name)) for name in ALGORITHMS}
    assert set(AnomalyDetector.__subclasses__()) == reachable


def test_an_unknown_algorithm_is_refused():
    with pytest.raises(ValueError, match="Unknown algorithm"):
        get_detector("wishful-thinking")


@pytest.mark.parametrize("algorithm", ALGORITHMS)
class TestEachDetectorAnswersTheSameFourQuestions:
    """The sweep: one input shape, three implementations, one expected answer."""

    def test_a_jump_from_a_flat_baseline_is_an_anomaly(self, algorithm):
        """Zero variance is the divide-by-zero case, and the important one."""
        result = _detect(algorithm, CONSTANT, 500.0)
        assert result.is_anomaly is True
        assert result.score == float("inf")

    def test_a_jump_from_a_flat_baseline_is_severe(self, algorithm):
        """A metric that never moved and then moved is not a `low` finding.

        IQR graded every flat-baseline deviation `low` - a 100x jump and a 10%
        one alike - because its severity escalation is guarded by `iqr > 0` and
        the zero case fell through to the initialised value. Its two siblings
        return `high` from their own constant-baseline branches, and the same
        IQR branch already scores the deviation `inf`.
        """
        assert _detect(algorithm, CONSTANT, 500.0).severity == "high"
        assert _detect(algorithm, CONSTANT, 5.5).severity == "high"

    def test_no_change_from_a_flat_baseline_is_not(self, algorithm):
        """Guard: the case above must not pass by flagging everything."""
        assert _detect(algorithm, CONSTANT, 5.0).is_anomaly is False

    def test_a_far_outlier_against_a_varied_baseline_is_an_anomaly(self, algorithm):
        assert _detect(algorithm, VARIED, 500.0).is_anomaly is True

    def test_a_typical_value_against_a_varied_baseline_is_not(self, algorithm):
        assert _detect(algorithm, VARIED, 10.0).is_anomaly is False


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_the_score_survives_json(algorithm):
    """A flat baseline scores infinity, and JSON has no infinity.

    Pydantic clamps it to a finite number on serialisation; `heldtospec watch
    --json` would otherwise emit the `Infinity` token, which Python accepts and
    every strict JSON reader rejects.
    """
    result = _detect(algorithm, CONSTANT, 500.0)
    assert result.score == float("inf")

    payload = result.model_dump_json()

    def reject(token):
        raise AssertionError(f"non-standard JSON token {token!r}")

    parsed = json.loads(payload, parse_constant=reject)
    assert parsed["score"] == pytest.approx(1e308)


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_sensitivity_only_ever_widens(algorithm):
    """Whatever `low` flags, `medium` and `high` must flag too.

    Checked over a range rather than one value, because a single borderline
    point can satisfy the ordering by accident.
    """
    flagged = {
        level: {
            value
            for value in range(8, 40)
            if _detect(algorithm, VARIED, float(value), sensitivity=level).is_anomaly
        }
        for level in ("low", "medium", "high")
    }
    assert flagged["low"] <= flagged["medium"] <= flagged["high"]
    assert flagged["low"], "no value flagged at any sensitivity; the sweep is vacuous"


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_learn_reports_the_sample_count_it_was_given(algorithm):
    detector = get_detector(algorithm)
    assert detector.learn(VARIED).sample_count == len(VARIED)
    assert detector.learn([]).sample_count == 0


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_min_samples_is_deliberately_the_callers_gate(algorithm):
    """`detect` takes a config carrying `min_samples` and does not apply it.

    `cli/watch.py` checks `sample_count < min_samples` and skips before ever
    calling a detector, which is where the check belongs - the detector cannot
    say "no opinion", only "anomaly" or "not". This test records that division
    so that adding gating here becomes a deliberate change rather than a
    silent one, and so nobody reads the ignored field as a bug.
    """
    thin = [10.0, 11.0, 9.0, 10.0]
    assert _detect(algorithm, thin, 500.0, min_samples=1000).is_anomaly is True
