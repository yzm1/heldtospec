"""Three implementations of one preflight gate, and which one ships.

`validate_metric_capabilities` decides whether a metric may run under a
scope -- whether `value_anomaly_zscore`, which needs ordered rows and
per-column iteration, can be attached to a scope that provides neither. It
exists three times, in 55, 58 and 64 lines:

    validator.py                 imported by planning.py -- this is the one
                                 that runs
    cli/introspection.py         cli/main.py imports two other names from
                                 this module and never this one
    validation/capabilities.py   imported by one test file and nothing else

The comment in `cli/introspection.py` records an earlier round of this: the
check read `requires_capabilities` off the unwrapped callable, an attribute
`register()` never sets, so it accepted everything -- "only the copy in
validator.py, which no production code calls, read the metadata and worked".
That parenthetical is now the wrong way round. `planning.py` imports from
`validator.py`, so the copy described as unreachable is the shipping one.

This file holds the three to each other. It does not consolidate them --
deleting two functions and repointing two test files is a design decision
about a public module path, recorded under "Open decisions" instead. What it
does is make drift loud: today the three agree on every case that reaches
production, and if that stops being true, this fails rather than one copy
quietly diverging from the one users run.

The one divergence is deliberate and pinned as such: on an unknown metric
name the two unreachable copies raise, and the shipping one returns and lets
`get_metric_metadata` raise a few lines later. The later error is the better
one -- it lists every available metric, which is what a typo needs -- so the
disagreement is recorded rather than levelled.
"""

from __future__ import annotations

import pytest

from heldtospec.capabilities import ScopeCapability
from heldtospec.cli.introspection import (
    validate_metric_capabilities as introspection_check,
)
from heldtospec.config.models import AnalysisTask
from heldtospec.errors import ConfigError
from heldtospec.validation.capabilities import (
    validate_metric_capabilities as validation_check,
)
from heldtospec.validator import validate_metric_capabilities as shipping_check

ALL_CAPABILITIES = set(ScopeCapability)
COLUMNS_ONLY = {ScopeCapability.ITERATES_OVER_COLUMNS}

#: Metrics that declare capability requirements. If this list ever empties,
#: every agreement assertion below becomes vacuous, which
#: `test_the_fixture_metrics_still_declare_requirements` guards.
DEMANDING_METRICS = ["value_anomaly_zscore", "cross_run_output_stability"]

IMPLEMENTATIONS = [
    pytest.param(shipping_check, id="validator(shipping)"),
    pytest.param(introspection_check, id="cli.introspection"),
    pytest.param(validation_check, id="validation.capabilities"),
]


def _task(metric: str) -> AnalysisTask:
    return AnalysisTask(
        name="t", dataset="d", scope="each_column", default_metrics=[metric]
    )


def _outcome(check, task, capabilities) -> str:
    try:
        check(task, capabilities)
    except ConfigError:
        return "refused"
    return "accepted"


def test_the_shipping_check_is_the_one_planning_imports():
    """States the fact the rest of the file depends on, so that a future
    reader does not have to trace it -- and so that repointing `planning` at
    a different copy fails here rather than silently."""
    import heldtospec.planning as planning
    import heldtospec.validator as validator

    assert planning.validate_metric_capabilities is (
        validator.validate_metric_capabilities
    )


def test_the_fixture_metrics_still_declare_requirements():
    """Non-vacuity for everything below. A metric that requires nothing is
    accepted by every implementation under every capability set, so if these
    two ever stopped declaring requirements the agreement tests would pass
    without exercising anything."""
    from heldtospec.metric_loader import discover_and_load_all_metrics
    from heldtospec.registry import get_metric_metadata

    discover_and_load_all_metrics()

    for metric in DEMANDING_METRICS:
        assert get_metric_metadata(metric).capabilities


@pytest.mark.parametrize("check", IMPLEMENTATIONS)
@pytest.mark.parametrize("metric", DEMANDING_METRICS)
def test_a_scope_providing_everything_is_accepted(check, metric: str):
    assert _outcome(check, _task(metric), ALL_CAPABILITIES) == "accepted"


@pytest.mark.parametrize("check", IMPLEMENTATIONS)
@pytest.mark.parametrize("metric", DEMANDING_METRICS)
def test_a_scope_providing_too_little_is_refused(check, metric: str):
    """Both metrics need more than column iteration, so a scope offering
    only that must be refused by all three."""
    assert _outcome(check, _task(metric), COLUMNS_ONLY) == "refused"


@pytest.mark.parametrize("check", IMPLEMENTATIONS)
def test_a_metric_requiring_nothing_is_accepted_by_a_scope_providing_nothing(
    check,
):
    assert _outcome(check, _task("row_count"), set()) == "accepted"


@pytest.mark.parametrize("metric", [*DEMANDING_METRICS, "row_count"])
@pytest.mark.parametrize(
    "capabilities", [ALL_CAPABILITIES, COLUMNS_ONLY, set()], ids=["all", "cols", "none"]
)
def test_all_three_reach_the_same_verdict(metric: str, capabilities):
    """The assertion that matters. The cases above pin each implementation to
    a verdict a human wrote down; this one holds them to each other, and
    keeps holding if someone extends one implementation's behaviour without
    the others."""
    task = _task(metric)
    verdicts = {
        _outcome(check.values[0], task, capabilities) for check in IMPLEMENTATIONS
    }

    assert len(verdicts) == 1, f"{metric} under {capabilities}: {verdicts}"


class TestTheOneDivergence:
    """An unknown metric name, pinned rather than levelled."""

    def test_the_unreachable_copies_refuse_it(self):
        assert (
            _outcome(introspection_check, _task("no_such_metric"), set()) == "refused"
        )
        assert _outcome(validation_check, _task("no_such_metric"), set()) == "refused"

    def test_the_shipping_copy_leaves_it_to_the_registry(self):
        """Deliberate, not an oversight. `planning` calls this and then
        `get_metric_metadata`, whose error lists every available metric --
        which is what a mistyped name needs. Refusing here first would
        replace that with a terser message about capabilities."""
        assert _outcome(shipping_check, _task("no_such_metric"), set()) == "accepted"

    def test_and_the_registry_does_refuse_it_with_the_better_message(self):
        """Non-vacuity for the test above: the shipping copy passing an
        unknown metric through is only acceptable because something else
        catches it."""
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_metric_metadata

        discover_and_load_all_metrics()

        with pytest.raises(ConfigError) as raised:
            get_metric_metadata("no_such_metric")

        assert "no_such_metric" in str(raised.value)
        assert "row_count" in str(raised.value), "the message should list what exists"
