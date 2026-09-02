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

import pytest

import heldtospec
from heldtospec.capabilities import MetricInputMode
from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.registry import _REGISTRY, clear_registry, register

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


#: This file reviews the metrics *this repository* ships. A third-party plugin
#: registering its own is the plugin system working, not an unclassified
#: built-in, and the repo cannot pin a set it does not own.
#:
#: Derived from the package rather than written out, because a stale literal
#: here would match nothing and quietly filter the entire registry away - and
#: this package has been renamed once already.
BUILTIN_PACKAGE = heldtospec.__name__


def _owning_package(metadata) -> str:
    """The distribution a registered metric came from.

    Metrics are registered as plain functions and as class instances; only the
    former carry `__module__` directly.
    """
    target = metadata.callable
    module = getattr(target, "__module__", None) or type(target).__module__
    return module.split(".", 1)[0]


def _registry():
    """Return a fresh built-in registry without leaking global test state.

    Plugin-owned metrics are excluded, which is what "built-in" always meant
    here - the docstring said so while the helper returned everything
    `discover_and_load_all_metrics` could find. That made every assertion below
    depend on what happened to be pip-installed rather than on the code: when
    `heldtospec-llm` and `heldtospec-ml` became editable installs in the dev container,
    the count went 83 -> 86 and four tests failed without a metric being added.

        heldtospec      83   <- the reviewed set
        heldtospec_llm   2   reasoning_consistency_heuristic,
                         reasoning_quality_assessment_llm
        heldtospec_ml    1   linreg_r2
    """
    original_registry = dict(_REGISTRY)
    try:
        clear_registry()
        discover_and_load_all_metrics()
        return {
            name: metadata
            for name, metadata in _REGISTRY.items()
            if _owning_package(metadata) == BUILTIN_PACKAGE
        }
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


def test_the_builtin_filter_does_not_swallow_the_registry():
    """Guard: every assertion above reads a *filtered* registry, so the filter
    matching nothing would make them vacuous rather than failing."""
    registry = _registry()
    assert len(registry) == REGISTERED_METRIC_COUNT
    assert {_owning_package(metadata) for metadata in registry.values()} == {
        BUILTIN_PACKAGE
    }


def test_plugin_metrics_are_the_only_thing_excluded():
    """What the filter removes must be plugin-owned, never a built-in.

    Skipped when no metric plugin is installed - there is then nothing to
    exclude and the check would assert nothing.
    """
    original_registry = dict(_REGISTRY)
    try:
        clear_registry()
        discover_and_load_all_metrics()
        everything = dict(_REGISTRY)
    finally:
        clear_registry()
        _REGISTRY.update(original_registry)

    excluded = {
        name
        for name, metadata in everything.items()
        if _owning_package(metadata) != BUILTIN_PACKAGE
    }
    if not excluded:
        pytest.skip("no third-party metric plugins installed in this environment")

    assert excluded.isdisjoint(SLICE_METRICS)
    assert excluded.isdisjoint(PREDICTOR_TARGET_METRICS)
    assert len(everything) == REGISTERED_METRIC_COUNT + len(excluded)
