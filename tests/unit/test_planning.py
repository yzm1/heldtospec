from dataclasses import FrozenInstanceError
from unittest.mock import MagicMock, patch

import polars as pl
import pytest

from heldtospec.actions import ResultAction
from heldtospec.cancellation import CancellationToken, OperationCancelledError
from heldtospec.capabilities import MetricInputMode
from heldtospec.cli.runner import run_pipeline
from heldtospec.config import AnalysisTask, DataSourceDefinition, FileSource, RootConfig
from heldtospec.errors import ConfigError, DataIngestError, ExitCode
from heldtospec.hooks.base import PipelineHook
from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.pipeline_executor import PipelineExecutor
from heldtospec.planning import build_execution_plan
from heldtospec.plugin_contract import DiscoveredPlugin
from heldtospec.registry import MetricMetadata


@pytest.fixture(scope="module", autouse=True)
def _metrics_are_loaded():
    discover_and_load_all_metrics()


def _config(task: AnalysisTask | None = None) -> RootConfig:
    return RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="orders",
                files=[FileSource(alias="input", path="unused.csv")],
            )
        ],
        analysis_tasks=[
            task
            or AnalysisTask(
                name="quality",
                dataset="orders",
                scope="each_column",
                columns={"amount": ["column_null_percentage"]},
            )
        ],
    )


def _source_builder(*args, **kwargs):
    return pl.DataFrame(
        {"id": [1, 2], "amount": [10.0, None], "region": ["a", "b"]}
    ).lazy()


def _plan(config: RootConfig, **kwargs):
    return build_execution_plan(
        config,
        degradation_mode="strict",
        source_builder=_source_builder,
        **kwargs,
    )


def test_plan_is_immutable_and_materializes_isolated_configs():
    config = _config()
    plan = _plan(config)

    with pytest.raises(FrozenInstanceError):
        plan.plan_id = "changed"  # type: ignore[misc]
    with pytest.raises(TypeError):
        plan.source_frames()["other"] = (pl.DataFrame().lazy(), 0.0)  # type: ignore[index]

    first = plan.materialize_config()
    second = plan.materialize_config()
    first.analysis_tasks.clear()

    assert first is not config
    assert len(second.analysis_tasks) == 1
    assert len(config.analysis_tasks) == 1


def test_plan_resolves_schema_columns_metrics_scope_and_plugins():
    plan = _plan(_config())

    assert plan.sources[0].schema == (
        ("id", "Int64"),
        ("amount", "Float64"),
        ("region", "String"),
    )
    assert [plugin.group for plugin in plan.sources[0].plugins] == [
        "heldtospec.ingest",
        "heldtospec.loaders",
    ]
    task = plan.tasks[0]
    assert task.columns == ("id", "amount", "region")
    assert task.scope.group == "heldtospec.scopes"
    assert task.metrics[0].name == "column_null_percentage"
    assert task.metrics[0].columns == ("amount",)
    assert task.metrics[0].plugin.version != "unknown"


def test_same_inputs_produce_the_same_plan_identity():
    config = _config()
    assert _plan(config).plan_id == _plan(config).plan_id


def test_parameterized_metric_occurrences_keep_their_own_columns():
    task = AnalysisTask(
        name="parameterized",
        dataset="orders",
        scope="each_column",
        columns={
            "amount": [{"name": "regex_match", "parameters": {"pattern": "^[0-9]+$"}}],
            "region": [{"name": "regex_match", "parameters": {"pattern": "^[a-z]+$"}}],
        },
    )

    metrics = _plan(_config(task)).tasks[0].metrics

    assert [metric.columns for metric in metrics] == [("amount",), ("region",)]


def test_static_metric_errors_fail_before_any_source_is_built():
    task = AnalysisTask(
        name="bad",
        dataset="orders",
        scope="table",
        checks=["definitely_not_a_metric"],
    )
    source_calls = 0

    def source_builder(*args, **kwargs):
        nonlocal source_calls
        source_calls += 1
        return pl.DataFrame({"a": [1]}).lazy()

    with pytest.raises(ConfigError, match="definitely_not_a_metric"):
        build_execution_plan(
            _config(task),
            degradation_mode="strict",
            source_builder=source_builder,
        )

    assert source_calls == 0


def test_missing_metric_parameter_fails_preflight():
    task = AnalysisTask(
        name="bad",
        dataset="orders",
        scope="each_column",
        checks=["regex_match"],
    )
    with pytest.raises(ConfigError, match="missing required parameter.*pattern"):
        _plan(_config(task), inspect_sources=False)


def test_unmatched_column_rule_fails_instead_of_becoming_dead_config():
    task = AnalysisTask(
        name="bad-column",
        dataset="orders",
        scope="each_column",
        columns={"ammount": ["column_null_percentage"]},
    )
    with pytest.raises(ConfigError, match="ammount.*matches no resolved column"):
        _plan(_config(task))


def test_threshold_for_unexecuted_metric_fails_preflight():
    task = AnalysisTask(
        name="bad-threshold",
        dataset="orders",
        scope="table",
        checks=["row_count"],
        thresholds={"column_mean": {"max": 10}},
    )
    with pytest.raises(ConfigError, match="will not execute.*column_mean"):
        _plan(_config(task))


def test_output_identity_and_resource_policy_are_pinned():
    action = ResultAction("output:test", lambda result: None)
    plan = _plan(_config(), output_actions=(action,), streaming=True)

    assert plan.outputs[0].name == "output:test"
    assert plan.resource_policy.streaming is True
    assert plan.resource_policy.degradation_mode == "strict"


def test_output_identity_uses_the_resolved_target_not_its_adapter():
    class OutputTarget:
        pass

    action = ResultAction(
        "configured_output:test",
        lambda result: None,
        implementation=OutputTarget,
    )

    output = _plan(_config(), output_actions=(action,)).outputs[0]

    assert output.implementation.endswith("OutputTarget")
    assert output.implementation_ref is OutputTarget


def test_runtime_consumes_the_planned_source_graph_without_reloading():
    config = _config(
        AnalysisTask(
            name="quality",
            dataset="orders",
            scope="table",
            checks=["row_count"],
        )
    )
    with (
        patch(
            "heldtospec.planning.build_dataset", side_effect=_source_builder
        ) as planned,
        patch(
            "heldtospec.pipeline_executor.build_dataset",
            side_effect=AssertionError("executor reloaded a planned source"),
        ),
    ):
        result = run_pipeline(config)

    assert planned.call_count == 1
    assert result.exit_code == ExitCode.SUCCESS
    assert result.metadata["plan_id"]


def test_allow_partial_plan_records_failed_source_and_runs_independent_work():
    config = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name=name,
                files=[FileSource(alias="input", path=f"{name}.csv")],
            )
            for name in ("healthy", "broken")
        ],
        analysis_tasks=[
            AnalysisTask(
                name=f"check_{name}",
                dataset=name,
                scope="table",
                checks=["row_count"],
            )
            for name in ("healthy", "broken")
        ],
        degradation={"continue_on_error": True},
    )

    def source_builder(source, **kwargs):
        if source.name == "broken":
            raise DataIngestError("source is unavailable")
        return pl.DataFrame({"id": [1, 2]}).lazy()

    plan = build_execution_plan(
        config,
        degradation_mode="allow_partial",
        source_builder=source_builder,
    )
    assert [source.name for source in plan.sources] == ["healthy"]
    assert [(failure.name, failure.error) for failure in plan.source_failures] == [
        ("broken", "source is unavailable")
    ]
    assert plan.source_errors() == {"broken": "DataIngestError: source is unavailable"}
    repeated = build_execution_plan(
        config,
        degradation_mode="allow_partial",
        source_builder=source_builder,
    )
    assert repeated.plan_id == plan.plan_id

    with patch("heldtospec.planning.build_dataset", side_effect=source_builder):
        result = run_pipeline(config)

    assert result.exit_code == ExitCode.PARTIAL_SUCCESS
    assert [record["task"] for record in result.records] == [
        "check_healthy",
        "check_broken",
    ]
    assert [record["metric"] for record in result.records] == [
        "row_count",
        "DATASOURCE_ERROR",
    ]
    assert [(task["name"], task["status"]) for task in result.task_outcomes] == [
        ("check_healthy", "success"),
        ("check_broken", "skipped"),
    ]


def test_allow_partial_never_downgrades_a_configuration_error():
    def invalid_source(*args, **kwargs):
        raise ConfigError("source declaration is invalid")

    with pytest.raises(ConfigError, match="source declaration is invalid"):
        build_execution_plan(
            _config(),
            degradation_mode="allow_partial",
            source_builder=invalid_source,
        )


def test_planning_honors_cancellation_before_source_work():
    token = CancellationToken()
    token.cancel()

    with pytest.raises(OperationCancelledError):
        _plan(_config(), cancellation_token=token)


def test_plan_rejects_a_metric_registry_change_before_execution():
    plan = _plan(_config())
    original = plan.tasks[0].metrics[0].plugin

    def replacement(frame):
        return 0.0

    changed = MetricMetadata(
        callable=replacement,
        name=original.name,
    )
    with patch("heldtospec.planning.get_metric_metadata", return_value=changed):
        with pytest.raises(ConfigError, match="implementation changed after planning"):
            plan.verify_implementations()


def test_plan_rejects_a_metric_input_mode_change_before_execution():
    plan = _plan(_config())
    original = plan.tasks[0].metrics[0].plugin
    changed = MetricMetadata(
        callable=original.implementation_ref,
        name=original.name,
        input_mode=MetricInputMode.SLICE,
    )

    with patch("heldtospec.planning.get_metric_metadata", return_value=changed):
        with pytest.raises(ConfigError, match="input mode changed after planning"):
            plan.verify_implementations()


def test_planned_hook_class_is_instantiated_without_rediscovery():
    class PlannedHook(PipelineHook):
        pass

    entry_point = MagicMock()
    entry_point.load.return_value = PlannedHook
    plugin = DiscoveredPlugin(
        group="heldtospec.hooks",
        name="planned",
        value="test:PlannedHook",
        distribution="test-hooks",
        distribution_version="2.4",
        heldtospec_requirement="heldtospec>=0.3,<0.4",
        entry_point=entry_point,
    )

    with patch("heldtospec.planning.discover_entry_points", return_value=(plugin,)):
        plan = _plan(_config())
    with patch(
        "heldtospec.hooks.manager.discover_entry_points",
        side_effect=AssertionError("planned hooks must not be rediscovered"),
    ):
        executor = PipelineExecutor(planned_hooks=plan.hook_implementations())

    assert plan.hooks[0].version == "2.4"
    assert isinstance(executor.hook_manager.hooks[0], PlannedHook)
