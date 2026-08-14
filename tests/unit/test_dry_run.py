from unittest.mock import MagicMock, patch

import pytest

from quivra.config import AnalysisTask, DataSourceDefinition, RootConfig
from quivra.dry_run import DryRunConfig, DryRunExecutor, DryRunLevel, ExecutionPlan


@pytest.fixture
def basic_config():
    ds = DataSourceDefinition(name="ds1", files=[], join=[])
    task = AnalysisTask(
        name="task1", dataset="ds1", default_metrics=["row_count"], view="table"
    )
    return RootConfig(data_sources=[ds], analysis_tasks=[task])


def test_dry_run_config_defaults():
    cfg = DryRunConfig()
    assert cfg.level == DryRunLevel.PLAN
    assert cfg.check_source_paths is True


def test_executor_plan_structure(basic_config):
    executor = DryRunExecutor(basic_config, DryRunConfig(level=DryRunLevel.PLAN))

    # Mock validator dependencies
    with (
        patch("quivra.validator.validate_data_source") as mock_validate_ds,
        patch("quivra.registry.get_metric_metadata"),
        patch(
            "quivra.config.utils.get_all_metrics_from_task"
        ) as mock_get_metrics_from_task,
    ):
        # Setup mocks
        mock_validate_ds.return_value = MagicMock()  # generic schema object
        mock_get_metrics_from_task.return_value = [("row_count", {})]

        plan = executor.create_plan()

        assert isinstance(plan, ExecutionPlan)
        assert plan.valid is True
        assert len(plan.sources) == 1
        assert "ds1" in plan.sources
        assert len(plan.tasks) == 1
        assert "task1" in plan.tasks
        assert plan.metric_count == 1

        # Check steps
        ids = [s.id for s in plan.steps]
        assert "load_ds1" in ids
        assert "compute_task1" in ids


def test_executor_invalid_metric(basic_config):
    executor = DryRunExecutor(basic_config, DryRunConfig(level=DryRunLevel.PLAN))

    with (
        patch("quivra.validator.validate_data_source") as mock_validate_ds,
        patch(
            "quivra.registry.get_metric_metadata",
            side_effect=KeyError("metric not found"),
        ),
        patch(
            "quivra.config.utils.get_all_metrics_from_task"
        ) as mock_get_metrics_from_task,
    ):
        mock_validate_ds.return_value = MagicMock()
        mock_get_metrics_from_task.return_value = [("bad_metric", {})]

        plan = executor.create_plan()

        assert plan.valid is False
        assert len(plan.issues) > 0
        assert plan.issues[0].code == "E1003"  # UNKNOWN_METRIC


# --- A dry run must REPORT problems, not abort on the first one -----------


def _cfg_with(tasks):
    from quivra.config import DataSourceDefinition, FileSource

    return RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="ds1", files=[FileSource(alias="a", path="nonexistent.csv")]
            )
        ],
        analysis_tasks=tasks,
    )


def test_unknown_metric_is_collected_not_raised():
    """get_metric_metadata raises ConfigError, but the handler caught KeyError.

    So the first unknown metric aborted the entire dry run instead of being
    recorded - defeating the point of --plan, which is to surface every problem
    before anything runs.
    """
    cfg = _cfg_with(
        [
            AnalysisTask(
                name="t",
                dataset="ds1",
                scope="each_column",
                default_metrics=["definitely_not_a_metric"],
            )
        ]
    )
    plan = DryRunExecutor(
        cfg, DryRunConfig(check_source_paths=False)
    ).create_plan()

    assert plan.valid is False
    assert any("definitely_not_a_metric" in str(i.message) for i in plan.issues)


def test_task_referencing_unknown_source_invalidates_plan():
    """A task pointing at a source that isn't defined can never run.

    The plan previously reported valid=True and emitted a compute step whose
    depends_on referenced a load step that does not exist.
    """
    cfg = _cfg_with(
        [
            AnalysisTask(
                name="t",
                dataset="MISSPELLED",
                scope="each_column",
                default_metrics=["row_count"],
            )
        ]
    )
    plan = DryRunExecutor(
        cfg, DryRunConfig(check_source_paths=False)
    ).create_plan()

    assert plan.valid is False
    assert any("MISSPELLED" in str(i.message) for i in plan.issues)


def test_all_problems_reported_in_one_pass():
    """Several independent problems must all appear, not just the first."""
    cfg = _cfg_with(
        [
            AnalysisTask(
                name="t1",
                dataset="ds1",
                scope="each_column",
                default_metrics=["no_such_metric"],
            ),
            AnalysisTask(
                name="t2",
                dataset="MISSPELLED",
                scope="each_column",
                default_metrics=["row_count"],
            ),
        ]
    )
    plan = DryRunExecutor(
        cfg, DryRunConfig(check_source_paths=False)
    ).create_plan()

    assert plan.valid is False
    assert len(plan.issues) >= 2, "each independent problem should be reported"
