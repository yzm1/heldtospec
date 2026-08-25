"""Adding a metric must force a decision about its input shape.

`input_mode` defaults to `MetricInputMode.COLUMN` (`registry.py`), so a
table-level metric registered without `input_mode=SLICE` is silently fanned
across every column - one record per column, carrying a column label the metric
never used, and one threshold violation per column. That is finding 411, fixed
in `a34c749` by annotating fourteen metric modules.

`test_builtin_input_modes_are_explicit` pins the contract for two metrics by
name. The defect arrives with the *next* metric someone adds, and the default
makes the omission invisible.

**A note on what does not work here, because the obvious test is a trap.** My
first attempt asserted that each metric's declared mode matches the records it
emits - a SLICE metric emitting one record with no column, a COLUMN metric one
per column. That test passes unconditionally: dispatch is *driven* by the
declared mode, so the two sides cannot disagree. Mis-declaring `row_count` as
COLUMN left it green. A behavioural check is no better: asking whether a COLUMN
metric's value actually varies by column flags five genuine COLUMN metrics on
heterogeneous data (column_uniqueness_percentage, duplicate_timestamps, encoding_check, type_mismatch_check, zero_variance_check),
because a column metric is perfectly entitled to return the same number twice.

So this is a golden set rather than a derivation. It cannot tell a right
classification from a wrong one - but it makes an *unconsidered* one impossible,
which is the failure mode that produced 411.
"""

from quivra.capabilities import MetricInputMode
from quivra.metric_loader import discover_and_load_all_metrics
from quivra.registry import _REGISTRY, clear_registry, register

# Every metric that consumes a whole slice. Adding a metric to the registry
# fails the count assertion below; classify it here (or leave it COLUMN
# deliberately) rather than letting the default decide.
SLICE_METRICS = frozenset(
    {
        "cardinality_match",
        "cardinality_ratio",
        "cardinality_violations",
        "column_existence",
        "column_order_check",
        "composite_key_unique",
        "correlation_bounds",
        "data_age_hours",
        "data_exists_in_slice",
        "duplicate_row_count",
        "expr_check",
        "foreign_key_null_rate",
        "freshness_check",
        "join_cardinality",
        "join_key_uniqueness",
        "judge_expert_score_consistency",
        "ks_test",
        "lookup_coverage",
        "no_extra_columns",
        "orphan_count",
        "orphan_rows",
        "partition_balance",
        "population_stability_index",
        "primary_key_valid",
        "referential_integrity",
        "referential_integrity_legacy",
        "referential_integrity_percentage",
        "row_count",
        "row_count_range",
        "schema_drift",
        "schema_match",
        "timestamp_ordering",
        "unique_key_check",
        "volume_anomaly",
    }
)

PREDICTOR_TARGET_METRICS = frozenset(
    {
        "pearson_r",
    }
)

REGISTERED_METRIC_COUNT = 83


def _registry():
    """Return a fresh built-in registry without leaking global test state."""
    original_registry = dict(_REGISTRY)
    try:
        clear_registry()
        discover_and_load_all_metrics()
        return dict(_REGISTRY)
    finally:
        clear_registry()
        _REGISTRY.update(original_registry)


def test_the_registry_size_is_pinned_so_additions_are_noticed():
    """The lever that makes the sets below meaningful: a new metric cannot slip
    in without someone editing this file."""
    registry = _registry()
    assert len(registry) == REGISTERED_METRIC_COUNT, (
        f"registry has {len(registry)} metrics, expected {REGISTERED_METRIC_COUNT}. "
        "Classify the new metric's input_mode in this file."
    )


def test_the_slice_metrics_are_exactly_the_reviewed_set():
    registry = _registry()
    actual = {n for n, m in registry.items() if m.input_mode is MetricInputMode.SLICE}
    assert actual == SLICE_METRICS, {
        "newly slice": sorted(actual - SLICE_METRICS),
        "no longer slice": sorted(SLICE_METRICS - actual),
    }


def test_the_predictor_target_metrics_are_exactly_the_reviewed_set():
    registry = _registry()
    actual = {
        n
        for n, m in registry.items()
        if m.input_mode is MetricInputMode.PREDICTOR_TARGET
    }
    assert actual == PREDICTOR_TARGET_METRICS


def test_everything_else_is_column_by_deliberate_default():
    """States the residual plainly: whatever is in neither set above is COLUMN,
    and that is the default, so the two sets are the whole of the review."""
    registry = _registry()
    column = {n for n, m in registry.items() if m.input_mode is MetricInputMode.COLUMN}
    assert column == set(registry) - SLICE_METRICS - PREDICTOR_TARGET_METRICS
    assert column, "no COLUMN metrics; the sets above have swallowed the registry"


def test_temporary_registrations_cannot_pollute_the_golden_set(registry_cleanup):
    """The contract must remain deterministic in the full test-suite order."""

    @register(input_mode=MetricInputMode.SLICE)
    def _temporary_slice_metric_for_registry_isolation(_data):
        return 1.0

    assert "_temporary_slice_metric_for_registry_isolation" in _REGISTRY
    assert "_temporary_slice_metric_for_registry_isolation" not in _registry()
