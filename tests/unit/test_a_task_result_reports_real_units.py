"""`duration_seconds` and `memory_delta_mb` must be what their names say.

Both are computed in `PipelineExecutor._run_single_task`, twice each -- once
on the success path and once in the exception handler -- and mutation left
every arithmetic operator in all four copies alive:

    duration_seconds = time.time() - start          # `-` -> `+` survived
    mem_delta_mb = (end_mem - start_mem) / (1024 * 1024)   # all three survived

They survived because nothing looked at the numbers. A task's duration and
memory reach `TaskResult`, the timing summary, and the hook payload, and every
existing assertion was about status and records. Flip the subtraction and a
half-second task reports 3.5 billion seconds; drop the division and it reports
its delta in bytes under a name ending `_mb`.

The awkward part is that a *mocked* task allocates nothing, so the true delta
is zero and several mutants produce zero too -- the test would pass against
all of them. So the executor reads a meter the fake task advances by a known
block, which is the only way the difference between "megabytes", "bytes" and
"the sum of both readings" is visible at all.

The meter is a stand-in, not the process's RSS. A real 32 MB allocation was
used first and held the arithmetic on Linux, but read a delta of exactly 0.0
on every macOS CI runner. What is under test is the executor's subtraction and
division, which do not depend on the platform; how each platform reads memory
is `test_a_memory_reading_is_bytes_by_either_route.py`'s subject.

Both paths are covered because they are two copies of the same three lines,
and a copy is what drifts: the failure path could start reporting bytes while
the success path stayed correct, and nothing would say so.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from heldtospec.config.models import AnalysisTask, DataSourceDefinition, RootConfig
from heldtospec.pipeline_executor import PipelineExecutor
from heldtospec.results import ExecutionStatus

#: What the fake task "allocates".
BLOCK_MB = 32

#: What the process already holds, so the sum of the two readings is far from
#: their difference.
BASELINE_BYTES = 400 * 1024 * 1024

#: The reading the executor takes before and after the task.
_meter = [BASELINE_BYTES]


@pytest.fixture
def config():
    cfg = MagicMock(spec=RootConfig)
    cfg.data_sources = [MagicMock(spec=DataSourceDefinition)]
    cfg.data_sources[0].name = "s"
    task = MagicMock(spec=AnalysisTask)
    task.name = "t"
    task.data_source_name = "s"
    task.scope = "table"
    task.scope_options = None
    cfg.analysis_tasks = [task]
    cfg.degradation = MagicMock()
    cfg.degradation.max_failures = None
    cfg.degradation.continue_on_error = True
    return cfg


@pytest.fixture(autouse=True)
def _reset_the_meter():
    _meter[0] = BASELINE_BYTES


def _allocate_and_answer(*args, **kwargs):
    _meter[0] += BLOCK_MB * 1024 * 1024
    return ([{"metric": "row_count", "value": 1.0}], 0, [])


def _allocate_and_fail(*args, **kwargs):
    _allocate_and_answer()
    raise RuntimeError("the metric exploded")


def run(config, task_behaviour):
    with (
        patch("heldtospec.pipeline_executor.build_dataset", return_value=MagicMock()),
        patch(
            "heldtospec.pipeline_executor.run_analysis_task",
            side_effect=task_behaviour,
        ),
        patch(
            "heldtospec.pipeline_executor.get_current_memory_usage",
            side_effect=lambda: _meter[0],
        ),
    ):
        return PipelineExecutor().execute(config).tasks[0]


class TestTheSuccessPath:
    def test_the_duration_is_an_elapsed_time(self, config):
        task = run(config, _allocate_and_answer)

        assert task.status is ExecutionStatus.SUCCESS
        # A wall-clock instant is ~1.8e9; an elapsed time is not.
        assert 0.0 <= task.duration_seconds < 60.0, task.duration_seconds

    def test_the_memory_delta_is_megabytes(self, config):
        """The unit, pinned by an allocation of a known size.

        Reporting bytes gives 33,554,432 and reporting the *sum* of the two
        readings gives 832. The delta is the block, exactly.
        """
        task = run(config, _allocate_and_answer)

        assert task.memory_delta_mb == BLOCK_MB, (
            f"{task.memory_delta_mb} MB reported after allocating {BLOCK_MB} MB"
        )


class TestTheFailurePath:
    """The second copy of the same three lines."""

    def test_the_duration_is_still_an_elapsed_time(self, config):
        task = run(config, _allocate_and_fail)

        assert task.status is ExecutionStatus.FAILURE
        assert task.error is not None
        assert 0.0 <= task.duration_seconds < 60.0, task.duration_seconds

    def test_the_memory_delta_is_still_megabytes(self, config):
        task = run(config, _allocate_and_fail)

        assert task.memory_delta_mb == BLOCK_MB, (
            f"{task.memory_delta_mb} MB reported after allocating {BLOCK_MB} MB"
        )


def test_the_fixture_really_moves_the_reading(config):
    """Without an allocation every mutant reports zero and passes.

    This is the premise the two memory assertions rest on, so it is stated
    rather than assumed: a task that allocates nothing shows no delta, and one
    that allocates shows it.
    """
    quiet = run(
        config, lambda *a, **k: ([{"metric": "row_count", "value": 1.0}], 0, [])
    )
    noisy = run(config, _allocate_and_answer)

    assert quiet.memory_delta_mb == 0
    assert noisy.memory_delta_mb > quiet.memory_delta_mb
