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

from quivra.capabilities import MetricInputMode
from quivra.metric_loader import discover_and_load_all_metrics
from quivra.registry import _REGISTRY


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


# Shapes that break arithmetic, which is where a silent NaN comes from.
_values = st.one_of(
    st.none(),
    st.floats(allow_nan=False, allow_infinity=False, width=32),
    st.floats(allow_nan=False, allow_infinity=True, width=32),
    st.integers(min_value=-10**6, max_value=10**6),
)


@pytest.mark.parametrize("metric_name", RUNNABLE)
@given(column=st.lists(_values, min_size=0, max_size=6))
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
