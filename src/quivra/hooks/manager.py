import logging
from importlib import metadata
from typing import TYPE_CHECKING, Any

import polars as pl

from ..log import logger
from .base import PipelineHook

if TYPE_CHECKING:
    from ..config import AnalysisTask, RootConfig
    from ..results import RunResult, TaskResult

ENTRY_POINT_GROUP = "quivra.hooks"


class HookManager:
    """
    Manages loading and execution of pipeline hooks.
    Safely broadcasts events to all registered hooks.
    """

    def __init__(self):
        self.hooks: list[PipelineHook] = []
        #: Whether `on_pipeline_end` has fired for the run in progress. Read by
        #: `PipelineExecutor.execute` so an abnormal exit can deliver the end
        #: event exactly once. Reset by `on_pipeline_start`, so an executor
        #: reused across runs starts each one clean.
        self.end_notified = False
        self._load_plugins()

    def register(self, hook: PipelineHook) -> None:
        """Add a hook in process, alongside the ones from entry points.

        Entry points were the only way in, so an in-process hook meant
        appending to `manager.hooks` directly - which is what
        `tests/unit/test_hooks.py` does twice. Every other extension point in
        quivra has a `register` (`registry.py`, `stable.py`, `resources.py`);
        this one did not.
        """
        if not isinstance(hook, PipelineHook):
            raise TypeError(
                f"hook must be a PipelineHook instance, got {type(hook).__name__}"
            )
        self.hooks.append(hook)

    def _load_plugins(self) -> None:
        """Load hooks from entry points."""
        try:
            # Use select() for Python 3.10+ or fallback
            try:
                eps = metadata.entry_points(group=ENTRY_POINT_GROUP)
            except TypeError:
                all_eps = metadata.entry_points()
                if hasattr(all_eps, "select"):
                    eps = all_eps.select(group=ENTRY_POINT_GROUP)
                else:
                    eps = all_eps.get(ENTRY_POINT_GROUP, [])

            for ep in eps:
                try:
                    plugin_cls = ep.load()
                    if not issubclass(plugin_cls, PipelineHook):
                        logger.warning(
                            f"Hook plugin '{ep.name}' is not a subclass of PipelineHook. Skipping."
                        )
                        continue

                    # Instantiate the hook
                    hook_instance = plugin_cls()
                    self.hooks.append(hook_instance)
                    logger.debug(f"Loaded hook plugin: {ep.name}")
                except Exception as e:
                    logger.warning(f"Failed to load hook plugin '{ep.name}': {e}")

        except Exception as e:
            logger.warning(f"Error validating hook entry points: {e}")

    def on_pipeline_start(self, config: "RootConfig") -> None:
        self.end_notified = False
        for hook in self.hooks:
            try:
                hook.on_pipeline_start(config)
            except Exception as e:
                logger.warning(f"Hook {hook} failed on_pipeline_start: {e}")

    def on_data_source_loaded(
        self, name: str, lf: pl.LazyFrame, duration: float
    ) -> None:
        for hook in self.hooks:
            try:
                hook.on_data_source_loaded(name, lf, duration)
            except Exception as e:
                logger.warning(f"Hook {hook} failed on_data_source_loaded: {e}")

    def on_task_start(self, task: "AnalysisTask") -> None:
        for hook in self.hooks:
            try:
                hook.on_task_start(task)
            except Exception as e:
                logger.warning(f"Hook {hook} failed on_task_start: {e}")

    def on_task_success(self, task: "AnalysisTask", result: "TaskResult") -> None:
        for hook in self.hooks:
            try:
                hook.on_task_success(task, result)
            except Exception as e:
                logger.warning(f"Hook {hook} failed on_task_success: {e}")

    def on_task_error(self, task: "AnalysisTask", error: Exception) -> None:
        for hook in self.hooks:
            try:
                hook.on_task_error(task, error)
            except Exception as e:
                logger.warning(f"Hook {hook} failed on_task_error: {e}")

    def on_pipeline_end(self, result: "RunResult") -> None:
        self.end_notified = True
        for hook in self.hooks:
            try:
                hook.on_pipeline_end(result)
            except Exception as e:
                logger.warning(f"Hook {hook} failed on_pipeline_end: {e}")
