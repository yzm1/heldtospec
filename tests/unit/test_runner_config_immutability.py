"""The execution boundary must not mutate its caller's resolved config."""

from unittest.mock import MagicMock, patch

import pytest

from heldtospec.cli.runner import run_pipeline
from heldtospec.config import AnalysisTask, RootConfig


def _task(name: str) -> AnalysisTask:
    return AnalysisTask(
        name=name,
        dataset="data",
        scope="table",
        checks=["row_count"],
    )


def test_executor_failure_cannot_mutate_the_callers_config_snapshot():
    rejected = _task("rejected")
    accepted = _task("accepted")
    config = RootConfig(analysis_tasks=[rejected, accepted])

    execution_config = config.model_copy(deep=True)
    plan = MagicMock()
    plan.plan_id = "immutable-plan"
    plan.materialize_config.return_value = execution_config
    plan.source_frames.return_value = {}

    with (
        patch("heldtospec.cli.runner.build_execution_plan", return_value=plan),
        patch(
            "heldtospec.cli.runner.PipelineExecutor.execute",
            side_effect=RuntimeError("executor failed"),
        ) as execute,
    ):
        with pytest.raises(RuntimeError, match="executor failed"):
            run_pipeline(config)

    assert [task.name for task in config.analysis_tasks] == ["rejected", "accepted"]
    received_config = execute.call_args.args[0]
    assert received_config is execution_config
    assert received_config is not config
    assert [task.name for task in received_config.analysis_tasks] == [
        "rejected",
        "accepted",
    ]
