"""No metric may report NaN as a success.

NaN is the one float a threshold cannot gate: `nan < rule.min` and
`nan > rule.max` are both False, so a NaN value satisfies every bound and the
run exits 0. Finding 399 was exactly that — `ks_test` on an all-null column
returned `MetricResult(value=nan, error=None)`, and a 100% null column passed a
drift gate in either direction.

`validation/thresholds.py` now refuses to compare NaN and warns that the rule
did not run, so the gate no longer lies. This asserts the other half of the
contract, at the source: a metric that cannot produce a number must say so in
`error` rather than hand back a NaN that looks like one.

Generative rather than enumerated, because the case that produced 399 was an
input nobody had thought to write down — all-null, in a metric whose sibling
guarded it. The strategies below deliberately include the shapes that break
arithmetic: empty frames, all-null columns, single rows, constants, and
non-finite values.
"""

import math

import polars as pl
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from heldtospec.capabilities import MetricInputMode
from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.registry import _REGISTRY


def _runnable_metrics():
    """Metrics with no *required* configuration, so a generated frame is enough.

    The first version of this filter excluded any metric declaring parameters at
    all, which quietly dropped `column_kurtosis` - whose only parameter,
    `excess`, has a default. That mattered: kurtosis carried the identical
    silent-NaN defect as `column_skewness`, and the narrower filter is the
    reason the sweep found one and not the other.
    """
    discover_and_load_all_metrics()

    def unconfigured(meta) -> bool:
        return not any(
            spec.get("required", False) for spec in (meta.parameters or {}).values()
        )

    return sorted(
        name
        for name, meta in _REGISTRY.items()
        if unconfigured(meta)
        and meta.input_mode is not MetricInputMode.PREDICTOR_TARGET
    )


RUNNABLE = _runnable_metrics()


def test_the_sweep_has_metrics_to_run():
    """Without this the parametrised tests below collect nothing and the file
    reports success having exercised no metric at all."""
    assert len(RUNNABLE) >= 15, RUNNABLE


#: Metrics that are selected by the filter above but cannot run on a generated
#: single-column frame, with the reason. They are exercised, raise, and are
#: excused by the `except Exception` below - which is right for this file's
#: contract but means they are not actually swept. Naming them keeps that
#: visible instead of letting it happen quietly.
CANNOT_RUN_ON_A_GENERIC_FRAME = {
    "judge_expert_score_consistency": "needs judge_score and mean_expert_score",
}


def test_no_metric_silently_excuses_itself_from_the_sweep():
    """The filter selects metrics by their *declared* parameters. Five metrics
    once took a mandatory argument and declared nothing, so they passed the
    filter, raised on every example, and were swallowed - counted toward a sweep
    that never exercised them. See `test_metric_parameters_match_their_
    signatures.py`, which fixes the cause.

    This asserts the effect: every metric the filter selects either runs, or is
    named above with a reason. It also fails when a named one starts working, so
    the list cannot rot into a permanent excuse.
    """
    frame = pl.LazyFrame({"a": [1.0, 2.0, 3.0]}, schema={"a": pl.Float64})

    raised, ran = set(), set()
    for metric_name in RUNNABLE:
        try:
            _REGISTRY[metric_name].callable(frame)
        except Exception:
            raised.add(metric_name)
        else:
            ran.add(metric_name)

    unexplained = sorted(raised - set(CANNOT_RUN_ON_A_GENERIC_FRAME))
    assert not unexplained, (
        f"selected by the sweep but raise on an ordinary frame: {unexplained}. "
        "They contribute nothing and look covered."
    )

    no_longer_needed = sorted(set(CANNOT_RUN_ON_A_GENERIC_FRAME) & ran)
    assert not no_longer_needed, (
        f"listed as unrunnable but they run now: {no_longer_needed}. Remove them."
    )


# Shapes that break arithmetic, which is where a silent NaN comes from.
_values = st.one_of(
    st.none(),
    st.floats(allow_nan=False, allow_infinity=False, width=32),
    st.floats(allow_nan=False, allow_infinity=True, width=32),
    st.integers(min_value=-(10**6), max_value=10**6),
)

# Curated columns, sampled alongside the generated ones.
#
# Relying on generation alone to reach these is a bad bet: `[+inf, -inf]` makes
# mean, sum, median and stddev all produce NaN, and drawing exactly those two
# values into one short list happens rarely enough that 40 examples missed it
# entirely and 2000 found it in one metric out of four. A property test is only
# as good as the corners its strategy actually reaches, so the corners that are
# already known to matter are named rather than hoped for.
_PATHOLOGICAL = [
    [],  # nothing to aggregate
    [0.0],  # single value: no variance
    [5.0, 5.0, 5.0],  # constant: no variance (finding 434)
    [None, None],  # all null
    [1.0, None, 3.0],  # partial null
    [float("inf"), float("-inf")],  # inf - inf is undefined
    [float("inf"), 1.0],  # mixed magnitude
    [1e308, -1e308],  # overflow on summation
    [0.0, -0.0],  # signed zero
]

_columns = st.one_of(
    st.sampled_from(_PATHOLOGICAL),
    st.lists(_values, min_size=0, max_size=6),
)


@pytest.mark.parametrize("metric_name", RUNNABLE)
@given(column=_columns)
@settings(
    max_examples=40,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
def test_a_metric_never_reports_nan_as_a_success(metric_name, column):
    metadata = _REGISTRY[metric_name]
    target = metadata.callable
    frame = pl.LazyFrame({"a": column}, schema={"a": pl.Float64})

    try:
        result = target(frame)
    except Exception:
        # Raising is a different contract, and not what this test judges. A
        # metric that cannot handle a shape may say so by raising; what it may
        # not do is answer with a number that is not one.
        return

    value = getattr(result, "value", None)
    if isinstance(value, float) and math.isnan(value):
        assert getattr(result, "error", None) is not None, (
            f"{metric_name} returned NaN with no error for {column!r} - "
            "a NaN satisfies every threshold, so this reports success"
        )


def test_infinity_from_finite_input_is_a_known_limit_not_a_regression():
    """Pins the overflow documented in `docs/PERFORMANCE.md`.

    A metric returning infinity is usually right -- `column_max` on a column
    containing infinity *is* infinity. The case worth watching is finite input
    producing an infinite answer, which is overflow rather than data:

        column_median([1e308, -1e308]) -> inf   (statistics.median gives 0.0)
        column_stddev([1e308, -1e308]) -> inf   (true value about 1.41e308)

    Both come from Polars' aggregation and are reported as-is. They are not
    guarded, because detecting them means proving the input finite before
    trusting the output -- a full column scan on every metric, for data
    already at the edge of the type.

    This test exists so the limit cannot widen unnoticed. If a metric outside
    this pair starts overflowing on finite input, it fails here and the
    decision gets made deliberately rather than shipped.
    """
    import math

    discover_and_load_all_metrics()
    finite_extremes = [1e308, -1e308]
    frame = pl.LazyFrame({"a": finite_extremes}, schema={"a": pl.Float64})

    overflowing = set()
    for name in RUNNABLE:
        try:
            result = _REGISTRY[name].callable(frame)
        except Exception:
            continue
        value = getattr(result, "value", None)
        if (
            isinstance(value, float)
            and math.isinf(value)
            and getattr(result, "error", None) is None
        ):
            overflowing.add(name)

    known = {"column_median", "column_stddev", "cross_run_output_stability"}
    assert overflowing <= known, (
        f"metrics newly overflowing on finite input: {sorted(overflowing - known)}. "
        "An infinite result satisfies every `min:` threshold and fails every "
        "`max:` one, so a gate keeps working and quietly means something else."
    )
