"""The execution boundary must not mutate its caller's resolved config."""

from unittest.mock import patch

import pytest

from quivra.cli.runner import run_pipeline
from quivra.config import AnalysisTask, RootConfig
from quivra.errors import ConfigError


def _task(name: str) -> AnalysisTask:
    return AnalysisTask(
        name=name,
        dataset="data",
        scope="table",
        checks=["row_count"],
    )


def test_executor_failure_cannot_leave_the_callers_task_list_filtered():
    rejected = _task("rejected")
    accepted = _task("accepted")
    config = RootConfig(analysis_tasks=[rejected, accepted])

    def validate(task, _capabilities):
        if task.name == "rejected":
            raise ConfigError("incompatible")

    with (
        patch("quivra.cli.runner.get_scope") as get_scope,
        patch("quivra.cli.runner.validate_metric_capabilities", side_effect=validate),
        patch(
            "quivra.cli.runner.PipelineExecutor.execute",
            side_effect=RuntimeError("executor failed"),
        ) as execute,
    ):
        get_scope.return_value.provides_capabilities = set()
        with pytest.raises(RuntimeError, match="executor failed"):
            run_pipeline(config)

    assert [task.name for task in config.analysis_tasks] == ["rejected", "accepted"]
    execution_config = execute.call_args.args[0]
    assert execution_config is not config
    assert [task.name for task in execution_config.analysis_tasks] == ["accepted"]
