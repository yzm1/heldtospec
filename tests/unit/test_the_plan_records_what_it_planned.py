"""What reaches the execution plan, and what the plan is derived from.

`build_execution_plan` resolves a config into an immutable plan: which metrics
run over which columns, with which capabilities, under which degradation
policy. Everything downstream trusts it, and `plan_id` is a hash *of* it -- so
a field that silently empties does not merely lose information, it changes the
identity two runs are compared by.

Three of its decisions survived mutation.

`metadata.capabilities or ()` becoming `and` yields `()` for a metric that
*declares* capabilities, so the planned metric records none. Capabilities are
how a metric says it iterates over columns or accepts a grouped source, which
is what preflight compatibility is checked against -- an emptied set passes
every check, and the incompatibility surfaces at run time instead, as a metric
error blamed on the data.

`continue_on_error = (degradation_mode == "allow_partial")` becoming `!=`
inverts the policy the plan is built under: a strict run plans as though it
may continue past a failed source, and a partial run plans as though it may
not.

And the setup duration is the same subtraction this codebase gets wrong
everywhere it appears: flipped, a plan built in milliseconds reports a number
near the process epoch.
"""

from __future__ import annotations

import polars as pl
import pytest

from heldtospec.config.models import RootConfig
from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.planning import build_execution_plan

discover_and_load_all_metrics()

#: Declares ITERATES_OVER_COLUMNS and ACCEPTS_DATASOURCE_ORDERING. Only two
#: registered metrics declare any capability at all, which is why this one is
#: named rather than discovered: the property needs a metric that has some.
METRIC_WITH_CAPABILITIES = "value_anomaly_zscore"

#: `each_column` provides ITERATES_OVER_COLUMNS but not ordering, so preflight
#: *refuses* the metric above under it -- which is the check the mutation
#: disables, working. `grouped` provides both.
SCOPE_PROVIDING_THEM = "grouped"


@pytest.fixture
def data(tmp_path):
    path = tmp_path / "orders.csv"
    pl.DataFrame({"id": [1, 2, 3], "amount": [1.0, 2.0, 3.0]}).write_csv(path)
    return path


def config_for(
    data, metric: str, missing_source: bool = False, scope: str = "each_column"
) -> RootConfig:
    sources = [{"name": "s", "files": [{"alias": "a", "path": str(data)}]}]
    if missing_source:
        sources.append(
            {"name": "gone", "files": [{"alias": "b", "path": "/nope/absent.csv"}]}
        )
    return RootConfig.model_validate(
        {
            "sources": sources,
            "validate": [
                {
                    "name": "t",
                    "dataset": "s",
                    "scope": scope,
                    "checks": [metric],
                    **(
                        {"scope_options": {"group_by": "id", "order_by": "id"}}
                        if scope == "grouped"
                        else {}
                    ),
                }
            ],
        }
    )


def plan(config, **kwargs):
    return build_execution_plan(config, degradation_mode="strict", **kwargs)


def metrics_in(execution_plan):
    return [metric for task in execution_plan.tasks for metric in task.metrics]


class TestCapabilitiesReachThePlan:
    def test_a_metric_that_declares_capabilities_records_them(self, data):
        planned = metrics_in(
            plan(config_for(data, METRIC_WITH_CAPABILITIES, scope=SCOPE_PROVIDING_THEM))
        )

        assert planned, "the task planned no metrics at all"
        assert planned[0].capabilities, (
            f"{METRIC_WITH_CAPABILITIES} declares capabilities and the plan "
            "recorded none; preflight compatibility then has nothing to check"
        )
        assert "ITERATES_OVER_COLUMNS" in planned[0].capabilities

    def test_a_metric_that_declares_none_records_none(self, data):
        """The control, so "records them" is about the metric rather than
        about the field always being populated."""
        planned = metrics_in(plan(config_for(data, "column_mean")))

        assert planned[0].capabilities == ()

    def test_the_capabilities_are_sorted_and_named(self, data):
        """They are part of `plan_id`, so their order has to be stable across
        processes -- a set's iteration order is not."""
        planned = metrics_in(
            plan(config_for(data, METRIC_WITH_CAPABILITIES, scope=SCOPE_PROVIDING_THEM))
        )

        assert list(planned[0].capabilities) == sorted(planned[0].capabilities)


class TestThePlanIsBuiltUnderTheRequestedPolicy:
    def test_a_strict_plan_refuses_a_source_it_cannot_load(self, data):
        """Strict means stop. The plan raises rather than recording a failure
        and carrying on -- which is the whole difference between the modes."""
        from heldtospec.errors import FileNotFoundError_

        with pytest.raises(FileNotFoundError_):
            build_execution_plan(
                config_for(data, "column_mean", missing_source=True),
                degradation_mode="strict",
            )

    def test_a_partial_plan_records_the_failure_and_keeps_the_good_source(self, data):
        execution_plan = build_execution_plan(
            config_for(data, "column_mean", missing_source=True),
            degradation_mode="allow_partial",
        )

        failed = {failure.name for failure in execution_plan.source_failures}
        planned = {source.name for source in execution_plan.sources}

        assert "gone" in failed, execution_plan.source_failures
        assert "s" in planned, planned


class TestTheReportedSetupTime:
    def test_it_is_an_elapsed_time(self, data):
        """`time.perf_counter() - started`, flipped, reports a number near the
        process epoch instead of the milliseconds a plan takes."""
        execution_plan = plan(config_for(data, "column_mean"))

        for source in execution_plan.sources:
            assert 0.0 <= source.setup_duration_seconds < 60.0, (
                f"{source.name} reported {source.setup_duration_seconds}s of setup"
            )

    def test_a_failed_source_reports_one_too(self, data):
        """The second copy of the same subtraction, on the failure path."""
        execution_plan = build_execution_plan(
            config_for(data, "column_mean", missing_source=True),
            degradation_mode="allow_partial",
        )

        for failure in execution_plan.source_failures:
            assert 0.0 <= failure.setup_duration_seconds < 60.0, failure
