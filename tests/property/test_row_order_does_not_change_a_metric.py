"""Shuffling the rows must not change what a metric computes.

`docs/ROADMAP.md` listed row order among six areas covered by "registry-driven
property sweeps". Nulls and silent NaNs had one each; row order had none. A
metric whose answer moves when rows are reordered is wrong in a way nothing
else here would catch: every value is still present, every count still
matches, and the number that comes out is different.

Subjects come from the registry for the reason its sibling records -- a
hand-narrowed list "quietly dropped `column_kurtosis`", which carried the same
defect as `column_skewness`, and the narrow filter is why the sweep found one
and not the other.

One metric is excluded, and the exclusion is proved rather than declared. See
`test_the_excluded_metric_really_is_order_dependent`: if `monotonic_check`
ever stops depending on order, that test fails and this list must shrink.
That matters because the first version of this sweep found *zero*
order-dependent metrics -- the permutation compared two arbitrary orderings,
both non-monotonic, so `monotonic_check` returned the same answer for both
and looked order-independent. A sorted frame against a shuffled one is what
distinguishes them.
"""

import math

import polars as pl
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from heldtospec.capabilities import MetricInputMode, ScopeCapability
from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.registry import _REGISTRY

SORTED = [1.0, 2.0, 3.0, 4.0, 5.0]


#: Metrics that say so themselves. `ACCEPTS_DATASOURCE_ORDERING` is a metric
#: declaring it needs a scope that preserves row order, which is exactly the
#: claim "my answer depends on order". Derived rather than listed, so a metric
#: added later is excluded by its own declaration and not by editing this file.
def _declares_order_dependence() -> set[str]:
    discover_and_load_all_metrics()
    return {
        name
        for name, meta in _REGISTRY.items()
        if ScopeCapability.ACCEPTS_DATASOURCE_ORDERING in (meta.capabilities or set())
    }


#: Order-dependent without declaring it. `monotonic_check` answers "are these
#: values ascending", which is order by definition, and it does not carry the
#: capability -- adding one would restrict it to the single scope that
#: provides ordering, which is a behaviour change rather than a documentation
#: fix. So it is named here, and the test below makes it earn the place.
UNDECLARED_ORDER_DEPENDENT = {"monotonic_check"}


def _accepts_a_clean_float_column() -> list[str]:
    """Metrics needing no configuration that answer for a plain float column."""
    discover_and_load_all_metrics()
    frame = pl.LazyFrame({"col": SORTED})

    accepted = []
    for name, meta in _REGISTRY.items():
        needs_config = any(
            spec.get("required", False) for spec in (meta.parameters or {}).values()
        )
        if needs_config or meta.input_mode is MetricInputMode.PREDICTOR_TARGET:
            continue
        try:
            result = meta.callable(frame)
        except Exception:
            continue
        if result.error is None:
            accepted.append(name)
    return sorted(accepted)


CANDIDATES = _accepts_a_clean_float_column()
EXCLUDED = _declares_order_dependence() | UNDECLARED_ORDER_DEPENDENT
ORDER_INDEPENDENT = [name for name in CANDIDATES if name not in EXCLUDED]


def test_the_sweep_has_metrics_to_run():
    """Guard: an empty list would make every case below pass vacuously."""
    assert len(ORDER_INDEPENDENT) >= 30


def test_the_undeclared_exclusion_really_is_order_dependent():
    """A name added by hand must be earned, not asserted.

    Metrics excluded by their own `ACCEPTS_DATASOURCE_ORDERING` declaration
    need no proof here -- the declaration is the claim, and holding them to a
    behavioural demonstration would fail for one that is order-sensitive only
    on data this test does not generate. A name typed into
    `UNDECLARED_ORDER_DEPENDENT` has no such backing, so it has to show it.
    """
    discover_and_load_all_metrics()
    for name in UNDECLARED_ORDER_DEPENDENT:
        metric = _REGISTRY[name].callable
        ordered = metric(pl.LazyFrame({"col": SORTED}))
        shuffled = metric(pl.LazyFrame({"col": [3.0, 1.0, 5.0, 2.0, 4.0]}))

        assert ordered.value != shuffled.value, (
            f"'{name}' is excluded from the row-order sweep as order-dependent, "
            "and it is not. Remove it from UNDECLARED_ORDER_DEPENDENT so it is "
            "covered."
        )


def _same(left, right) -> bool:
    if left is None or right is None:
        return left is right
    if isinstance(left, float) and isinstance(right, float):
        if math.isnan(left) and math.isnan(right):
            return True
        return math.isclose(left, right, rel_tol=1e-9, abs_tol=1e-12)
    return bool(left == right)


@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    values=st.lists(
        st.floats(min_value=-1e6, max_value=1e6, allow_nan=False),
        min_size=1,
        max_size=12,
    ),
    permutation=st.randoms(use_true_random=True),
)
@pytest.mark.parametrize("metric_name", ORDER_INDEPENDENT)
def test_a_permutation_does_not_change_the_value(metric_name, values, permutation):
    shuffled = list(values)
    permutation.shuffle(shuffled)

    metric = _REGISTRY[metric_name].callable
    original = metric(pl.LazyFrame({"col": values}))
    reordered = metric(pl.LazyFrame({"col": shuffled}))

    if original.error is not None or reordered.error is not None:
        # Both orderings failing the same way is not an order defect.
        assert (original.error is None) == (reordered.error is None), (
            f"'{metric_name}' errored for one row order and not the other"
        )
        return

    assert _same(original.value, reordered.value), (
        f"'{metric_name}' returned {original.value!r} for {values} and "
        f"{reordered.value!r} for the same values reordered"
    )
