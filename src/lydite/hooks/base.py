from typing import TYPE_CHECKING

import polars as pl

if TYPE_CHECKING:
    from ..api import ValidationResult
    from ..config import AnalysisTask, RootConfig
    from ..results import TaskResult


class PipelineHook:
    """
    Abstract base class for pipeline event hooks.
    Implement methods to intercept pipeline lifecycle events.
    """

    def on_pipeline_start(self, config: "RootConfig") -> None:
        """Called when pipeline execution starts."""
        pass

    def on_data_source_loaded(
        self, name: str, lf: pl.LazyFrame, duration: float
    ) -> None:
        """Called after a data source is successfully built."""
        pass

    def on_task_start(self, task: "AnalysisTask") -> None:
        """Called before a task begins execution."""
        pass

    def on_task_success(self, task: "AnalysisTask", result: "TaskResult") -> None:
        """Called after a task completes successfully. result is TaskResult."""
        pass

    def on_task_error(self, task: "AnalysisTask", error: Exception) -> None:
        """Called when a task execution fails."""
        pass

    def on_pipeline_end(self, result: "ValidationResult") -> None:
        """Called once when a pipeline finishes with its public result."""
        pass
