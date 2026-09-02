"""Batching is an optimisation, so it must not change what a run reports.

Ten metrics carry `can_batch`, and `--batch-metrics` is the default. The batched
path does not go through the registry wrapper: `_evaluate_batched_metrics` reads
a Polars row and builds `MetricResult(value=val)` directly. The registry's
`_reject_silent_nan` - the guard finding 435 installed after `ks_test` handed
back a NaN that satisfied every threshold - wraps `metric_callable`, so it
covered the individual path and not this one.

The result, on a column mixing `+inf` and `-inf`:

    batched     column_mean  value=NaN   error=None
    unbatched   column_mean  value=ERROR: ... undefined result (NaN) ...

and end to end, with `thresholds: {column_mean: {max: 10}}` over the same file:

    $ heldtospec -c g.yaml                      -> exit 0
    $ heldtospec -c g.yaml --no-batch-metrics   -> exit 6

An optimisation flag decided whether a failure was reported. Worse, the silent
answer was the default one.

The fix moves the guard to `_process_metric_result`, the funnel every evaluation
path shares - slice, iterative-column, predictor/target and batched - rather than
patching the batched path alone, which would have left the next new path
uncovered.
"""

import math

import polars as pl
import pytest

from heldtospec.evaluator import _evaluate_batched_metrics, _process_metric_result
from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.metric_result import MetricResult
from heldtospec.registry import _REGISTRY, _reject_silent_nan

#: Columns whose aggregates are undefined, alongside ordinary ones.
#: Parameters a batchable metric needs before its expression is well defined.
#: Asserted rather than skipped below - a metric that silently produced no
#: expression would drop out of the sweep unnoticed.
PARAMS = {
    "column_percentile": {"p": 50}
}  # `p` is a percentage, per its declared parameter

COLUMNS = {
    "plain": [1.0, 2.0, 3.0, 4.0, 5.0],
    "withnull": [1.0, None, 3.0, None, 5.0],
    "allnull": [None, None, None, None, None],
    "constant": [7.0, 7.0, 7.0, 7.0, 7.0],
    "infs": [float("inf"), float("-inf"), 1.0, 2.0, 3.0],
    "dupes": [1.0, 1.0, 1.0, 2.0, 2.0],
}


# Loaded at import, not in a fixture: `pytest.mark.parametrize` is evaluated at
# collection time, and with the registry still empty then the sweep below
# collected zero cases and reported a skip. The first version of this file did
# exactly that - the vacuity trap it was written to close.
discover_and_load_all_metrics()
BATCHABLE = sorted(name for name, meta in _REGISTRY.items() if meta.can_batch)


def test_there_are_batchable_metrics_to_check():
    """Without this the sweep below can silently cover nothing."""
    assert len(BATCHABLE) >= 5, BATCHABLE


def test_a_nan_is_rejected_on_the_shared_funnel():
    """The funnel is what every path uses, so this is the fix's real subject."""
    processed = _process_metric_result(
        "column_mean", "t", MetricResult(value=float("nan"))
    )
    assert processed.get("error"), "a NaN passed through the funnel unflagged"
    assert "undefined" in processed["error"]


def test_an_ordinary_value_is_untouched():
    """Over-rejection would be its own defect."""
    processed = _process_metric_result("column_mean", "t", MetricResult(value=3.5))
    assert processed["value"] == 3.5
    assert not processed.get("error")


def test_a_none_value_is_left_alone():
    """`None` already means "no answer" and is handled by the threshold path;
    it must not be turned into an error."""
    processed = _process_metric_result("column_mean", "t", MetricResult(value=None))
    assert not processed.get("error")


def test_the_rejection_is_idempotent():
    """The individual path is wrapped by the registry *and* now passes through
    the funnel, so the guard runs on it twice. An already-rejected result has
    `value=None` and an `error`, and a second pass must leave both intact rather
    than double-wrapping the message."""
    rejected = _reject_silent_nan(MetricResult(value=float("nan")), "column_mean")
    again = _reject_silent_nan(rejected, "column_mean")
    assert again.value is None
    assert again.error == rejected.error


@pytest.mark.parametrize("metric_name", BATCHABLE)
def test_no_batchable_metric_reports_a_bare_nan(metric_name):
    """Driven through `_evaluate_batched_metrics`, not through the metric's
    `__call__`.

    Calling `metadata.callable` would go through the registry wrapper, which was
    already guarded - the first version of this test did that and passed against
    the unfixed code, testing the one path that never had the defect. The batched
    path builds `MetricResult` from a Polars row, and that is what has to be
    exercised.
    """
    metadata = _REGISTRY[metric_name]
    expression = getattr(metadata.callable, "expression", None)
    if expression is None:
        pytest.fail(f"{metric_name} declares can_batch but exposes no expression")

    for column, values in COLUMNS.items():
        frame = pl.LazyFrame({column: values}, schema={column: pl.Float64})
        # Same call the evaluator makes: keyword `col` and `dtype`, plus the
        # metric's own params.
        expr = expression(col=column, dtype=pl.Float64, **PARAMS.get(metric_name, {}))
        assert expr is not None, (
            f"{metric_name} produced no expression for {column!r}; the evaluator "
            "would fall back to individual execution and this case would go "
            "unchecked. Add its parameters to PARAMS."
        )

        rows = _evaluate_batched_metrics(
            frame, [(column, metric_name, {}, expr, {})], "t", None
        )
        for row in rows:
            value = row.get("value")
            if isinstance(value, float) and math.isnan(value):
                pytest.fail(
                    f"{metric_name} on {column!r} reported NaN through the "
                    f"batched path with error={row.get('error')!r}"
                )
