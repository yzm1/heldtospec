"""The exit code a direct `PipelineExecutor` run reports to hooks.

`_canonical_hook_result` adapts a `RunResult` into the public
`ValidationResult` that terminal hooks receive when somebody drives the
executor directly rather than through the CLI. Its middle section is one of
this project's three separate computations of "what did this run decide", and
`docs/ROADMAP.md` records collapsing them to one as the real fix. Until that
happens the three have to agree, and this one was held by nothing: a mutation
baseline on `pipeline_executor.py` left **every** comparison in it alive.

The mapping it implements, in the order the code applies it:

    FAILURE                        -> METRIC_ERROR
    PARTIAL                        -> PARTIAL_SUCCESS
    global errors, unless PARTIAL  -> DATA_ERROR
    violations, unless any record is an error -> THRESHOLD_VIOLATION

Each clause is a decision, and the two `unless`es are the interesting part:
they are precedence rules, and precedence is what an `and`/`or` swap destroys
without changing anything a happier test would look at. A run with both a
violation and a metric error must report the error -- reporting
THRESHOLD_VIOLATION would tell a caller the data broke a rule when the truth
is the rule was never evaluated.

The synthetic error record is the other half. A task that failed before
producing any record leaves nothing in the frame to say so, so one is added --
labelled `DATASOURCE_ERROR` when the task produced nothing at all, and
`TASK_EXECUTION_ERROR` when it produced rows that are themselves errors. That
distinction is the difference between "the source could not be read" and "the
metrics ran and failed", which is the first thing anyone debugging asks.
"""

from __future__ import annotations

import pytest

from heldtospec.config.models import RootConfig
from heldtospec.errors import ExitCode
from heldtospec.pipeline_executor import _canonical_hook_result
from heldtospec.results import ExecutionStatus, RunResult, TaskResult


def config() -> RootConfig:
    return RootConfig(sources=[], validate=[])


def measured(**overrides) -> dict:
    record = {
        "task_name": "t",
        "dataset": "s",
        "metric": "row_count",
        "column": None,
        "value": 5.0,
    }
    record.update(overrides)
    return record


def failed_metric() -> dict:
    """A row that `is_error_record` recognises."""
    return measured(metric="row_count", value="ERROR: boom", error="boom")


def run(status: ExecutionStatus, tasks=None, global_errors=None) -> RunResult:
    return RunResult(
        status=status,
        tasks=tasks or [],
        global_errors=global_errors or [],
        start_time=100.0,
        end_time=100.5,
    )


def task(
    name="t", status=ExecutionStatus.SUCCESS, records=None, violations=None, error=None
) -> TaskResult:
    return TaskResult(
        task_name=name,
        status=status,
        records=records if records is not None else [],
        violations=violations or [],
        error=error,
    )


class TestTheStatusMapping:
    def test_success_is_zero(self):
        result = _canonical_hook_result(
            config(), run(ExecutionStatus.SUCCESS, [task(records=[measured()])])
        )

        assert result.exit_code == ExitCode.SUCCESS

    def test_failure_is_a_metric_error(self):
        result = _canonical_hook_result(
            config(), run(ExecutionStatus.FAILURE, [task(records=[measured()])])
        )

        assert result.exit_code == ExitCode.METRIC_ERROR

    def test_partial_is_partial_success(self):
        result = _canonical_hook_result(
            config(), run(ExecutionStatus.PARTIAL, [task(records=[measured()])])
        )

        assert result.exit_code == ExitCode.PARTIAL_SUCCESS

    @pytest.mark.parametrize(
        "status", [ExecutionStatus.SKIPPED, ExecutionStatus.CANCELLED]
    )
    def test_a_status_with_no_mapping_stays_success(self, status):
        """The `if/elif` names two statuses and there are six. The rest fall
        through to SUCCESS, which is worth pinning: it is the answer a
        mis-specified status silently receives."""
        result = _canonical_hook_result(
            config(), run(status, [task(records=[measured()])])
        )

        assert result.exit_code == ExitCode.SUCCESS


class TestPrecedence:
    """The two `unless` clauses, which is where an and/or swap hides."""

    def test_a_global_error_becomes_a_data_error(self):
        result = _canonical_hook_result(
            config(),
            run(ExecutionStatus.FAILURE, [task(records=[measured()])], ["no source"]),
        )

        assert result.exit_code == ExitCode.DATA_ERROR

    def test_a_global_error_does_not_override_partial(self):
        """PARTIAL means some results are usable, and DATA_ERROR would say
        none are. The `!= PARTIAL_SUCCESS` guard is what keeps that true."""
        result = _canonical_hook_result(
            config(),
            run(ExecutionStatus.PARTIAL, [task(records=[measured()])], ["no source"]),
        )

        assert result.exit_code == ExitCode.PARTIAL_SUCCESS

    def test_no_global_error_leaves_the_status_mapping_alone(self):
        result = _canonical_hook_result(
            config(), run(ExecutionStatus.FAILURE, [task(records=[measured()])], [])
        )

        assert result.exit_code == ExitCode.METRIC_ERROR

    def test_a_violation_alone_is_a_threshold_violation(self):
        result = _canonical_hook_result(
            config(),
            run(
                ExecutionStatus.SUCCESS,
                [task(records=[measured()], violations=[{"metric": "row_count"}])],
            ),
        )

        assert result.exit_code == ExitCode.THRESHOLD_VIOLATION

    def test_an_error_record_outranks_a_violation(self):
        """The clause that matters most.

        Reporting THRESHOLD_VIOLATION here tells the caller the data broke a
        rule. The truth is a metric failed, so the rule was never evaluated --
        a different problem with a different fix.
        """
        result = _canonical_hook_result(
            config(),
            run(
                ExecutionStatus.SUCCESS,
                [
                    task(
                        records=[measured(), failed_metric()],
                        violations=[{"metric": "row_count"}],
                    )
                ],
            ),
        )

        assert result.exit_code != ExitCode.THRESHOLD_VIOLATION


class TestTheSyntheticErrorRecord:
    """A task that failed must leave something in the frame saying so."""

    def test_a_task_that_produced_nothing_is_a_datasource_error(self):
        result = _canonical_hook_result(
            config(),
            run(
                ExecutionStatus.FAILURE,
                [task(records=[], error="could not open orders.csv")],
            ),
        )

        metrics = result.results["metric"].to_list()
        assert "DATASOURCE_ERROR" in metrics, metrics

    def test_a_task_whose_rows_are_errors_is_an_execution_error(self):
        """Rows exist, and they are errors: the source was read and the
        metrics failed. A different answer to "what went wrong"."""
        result = _canonical_hook_result(
            config(),
            run(
                ExecutionStatus.FAILURE,
                [task(records=[failed_metric()], error="metric failed")],
            ),
        )

        metrics = result.results["metric"].to_list()
        assert "TASK_EXECUTION_ERROR" in metrics, metrics

    def test_a_task_with_good_rows_and_an_error_gets_no_synthetic_record(self):
        """The `not task.records or has_metric_errors` guard.

        The rows already say what happened, so adding a synthetic row would
        double-count the failure in every count derived from the frame.
        """
        result = _canonical_hook_result(
            config(),
            run(ExecutionStatus.PARTIAL, [task(records=[measured()], error="late")]),
        )

        metrics = result.results["metric"].to_list()
        assert metrics == ["row_count"], metrics

    def test_a_successful_task_gets_no_synthetic_record(self):
        result = _canonical_hook_result(
            config(), run(ExecutionStatus.SUCCESS, [task(records=[measured()])])
        )

        assert result.results["metric"].to_list() == ["row_count"]


class TestWhereARecordsDatasetComesFrom:
    """Records carry the task's data source, looked up from the config."""

    def test_the_dataset_is_resolved_from_the_task(self):
        """`(cfg.analysis_tasks or [])` becoming `and` yields an empty list
        for a config that *has* tasks, so the lookup table is empty and every
        record falls back to whatever the raw row happened to carry -- which,
        for a metric that does not set one, is nothing.
        """
        cfg = RootConfig.model_validate(
            {
                "sources": [
                    {"name": "orders", "files": [{"alias": "a", "path": "d.csv"}]}
                ],
                "validate": [
                    {
                        "name": "t",
                        "dataset": "orders",
                        "scope": "table",
                        "checks": ["row_count"],
                    }
                ],
            }
        )

        result = _canonical_hook_result(
            cfg, run(ExecutionStatus.SUCCESS, [task(records=[measured()])])
        )

        assert result.results["dataset"].to_list() == ["orders"]

    def test_a_config_with_no_tasks_leaves_the_row_as_it_was(self):
        """The control: the fallback is the row's own value, and it is used
        when there is genuinely nothing to look up."""
        result = _canonical_hook_result(
            config(), run(ExecutionStatus.SUCCESS, [task(records=[measured()])])
        )

        assert result.results["dataset"].to_list() == ["s"]


def test_the_reported_duration_is_never_negative():
    """`max(0.0, end - start)` guards a clock that went backwards.

    Swap the subtraction and a half-second run reports 200 seconds, which no
    relative check would notice.
    """
    result = _canonical_hook_result(
        config(), run(ExecutionStatus.SUCCESS, [task(records=[measured()])])
    )

    assert result.metadata["duration_seconds"] == pytest.approx(0.5)
