from collections.abc import Mapping
from typing import TYPE_CHECKING

import polars as pl

from ..errors import ExitCode, PluginLoadError
from ..log import logger
from ..plugin_contract import DuplicatePolicy, discover_entry_points
from .base import PipelineHook

if TYPE_CHECKING:
    from ..api import ValidationResult
    from ..config import AnalysisTask, RootConfig
    from ..results import TaskResult

ENTRY_POINT_GROUP = "heldtospec.hooks"


class HookManager:
    """
    Manages loading and execution of pipeline hooks.
    Safely broadcasts events to all registered hooks.
    """

    def __init__(
        self,
        duplicate_policy: DuplicatePolicy = DuplicatePolicy.ERROR,
        planned_plugins: Mapping[str, type[PipelineHook]] | None = None,
    ) -> None:
        self.hooks: list[PipelineHook] = []
        #: Whether `on_pipeline_end` has fired for the run in progress. Read by
        #: `PipelineExecutor.execute` so an abnormal exit can deliver the end
        #: event exactly once. Reset by `on_pipeline_start`, so an executor
        #: reused across runs starts each one clean.
        self.end_notified = False
        #: Hook failures from events that fire before a `ValidationResult`
        #: exists. Only `on_pipeline_end` had a result to record into, so a hook
        #: that broke during `on_task_start` produced a WARNING and nothing
        #: else - invisible to every consumer of the result, on a run that
        #: otherwise reported success. Held here and flushed at the end, so all
        #: hook failures arrive in the one place a caller already reads.
        self._deferred_failures: list[tuple[str, str]] = []
        if planned_plugins is None:
            self._load_plugins(duplicate_policy)
        else:
            for name, plugin_cls in planned_plugins.items():
                self.hooks.append(self._instantiate_plugin(name, plugin_cls, "plan"))

    def register(self, hook: PipelineHook) -> None:
        """Add a hook in process, alongside the ones from entry points.

        Entry points were the only way in, so an in-process hook meant
        appending to `manager.hooks` directly - which is what
        `tests/unit/test_hooks.py` does twice. Every other extension point in
        heldtospec has a `register` (`registry.py`, `stable.py`, `resources.py`);
        this one did not.
        """
        if not isinstance(hook, PipelineHook):
            raise TypeError(
                f"hook must be a PipelineHook instance, got {type(hook).__name__}"
            )
        self.hooks.append(hook)

    def _load_plugins(
        self, duplicate_policy: DuplicatePolicy = DuplicatePolicy.ERROR
    ) -> None:
        """Load hooks from entry points."""
        for plugin in discover_entry_points(
            ENTRY_POINT_GROUP, duplicate_policy=duplicate_policy
        ):
            plugin_cls = plugin.load()
            if not isinstance(plugin_cls, type) or not issubclass(
                plugin_cls, PipelineHook
            ):
                raise PluginLoadError(
                    f"Hook plugin '{plugin.name}' from {plugin.identity} must be "
                    "a PipelineHook subclass",
                    plugin_name=plugin.name,
                    entry_point=f"{plugin.group}:{plugin.value}",
                )
            hook_instance = self._instantiate_plugin(
                plugin.name, plugin_cls, plugin.identity
            )
            self.hooks.append(hook_instance)
            logger.debug(
                "Loaded hook plugin '%s' from %s", plugin.name, plugin.identity
            )

    @staticmethod
    def _instantiate_plugin(
        name: str, plugin_cls: type[PipelineHook], identity: str
    ) -> PipelineHook:
        if not isinstance(plugin_cls, type) or not issubclass(plugin_cls, PipelineHook):
            raise PluginLoadError(
                f"Hook plugin '{name}' from {identity} must be a PipelineHook subclass",
                plugin_name=name,
                entry_point="heldtospec.hooks",
            )
        try:
            return plugin_cls()
        except Exception as error:
            raise PluginLoadError(
                f"Failed to instantiate hook plugin '{name}' from {identity}: {error}",
                plugin_name=name,
                entry_point="heldtospec.hooks",
            ) from error

    @staticmethod
    def _hook_name(hook: "PipelineHook", event: str) -> str:
        return f"hook:{type(hook).__module__}.{type(hook).__qualname__}:{event}"

    def _defer_failure(
        self, hook: "PipelineHook", event: str, error: Exception
    ) -> None:
        self._deferred_failures.append((self._hook_name(hook, event), str(error)))

    def on_pipeline_start(self, config: "RootConfig") -> None:
        self.end_notified = False
        for hook in self.hooks:
            try:
                hook.on_pipeline_start(config)
            except Exception as e:
                logger.warning(f"Hook {hook} failed on_pipeline_start: {e}")
                self._defer_failure(hook, "on_pipeline_start", e)

    def on_data_source_loaded(
        self, name: str, lf: pl.LazyFrame, duration: float
    ) -> None:
        for hook in self.hooks:
            try:
                hook.on_data_source_loaded(name, lf, duration)
            except Exception as e:
                logger.warning(f"Hook {hook} failed on_data_source_loaded: {e}")
                self._defer_failure(hook, "on_data_source_loaded", e)

    def on_task_start(self, task: "AnalysisTask") -> None:
        for hook in self.hooks:
            try:
                hook.on_task_start(task)
            except Exception as e:
                logger.warning(f"Hook {hook} failed on_task_start: {e}")
                self._defer_failure(hook, "on_task_start", e)

    def on_task_success(self, task: "AnalysisTask", result: "TaskResult") -> None:
        for hook in self.hooks:
            try:
                hook.on_task_success(task, result)
            except Exception as e:
                logger.warning(f"Hook {hook} failed on_task_success: {e}")
                self._defer_failure(hook, "on_task_success", e)

    def on_task_error(self, task: "AnalysisTask", error: Exception) -> None:
        for hook in self.hooks:
            try:
                hook.on_task_error(task, error)
            except Exception as e:
                logger.warning(f"Hook {hook} failed on_task_error: {e}")
                self._defer_failure(hook, "on_task_error", e)

    def on_pipeline_end(self, result: "ValidationResult") -> None:
        self.end_notified = True
        # Flush what the earlier events could not record. They fire before a
        # result exists, which is why they only logged; this is the first point
        # at which there is somewhere to put them.
        for name, message in self._deferred_failures:
            result.record_action(name, "failure", error=message)
        self._deferred_failures.clear()

        pending_error: BaseException | None = None
        for hook in self.hooks:
            hook_name = f"hook:{type(hook).__module__}.{type(hook).__qualname__}"
            try:
                hook.on_pipeline_end(result)
            except Exception as e:
                logger.warning(f"Hook {hook} failed on_pipeline_end: {e}")
                result.record_action(hook_name, "failure", error=str(e))
            except BaseException as error:
                logger.warning("Hook %s interrupted on_pipeline_end: %s", hook, error)
                result.record_action(hook_name, "failure", error=str(error))
                if isinstance(error, KeyboardInterrupt):
                    result.promote_exit_code(ExitCode.CANCELLED)
                if pending_error is None:
                    pending_error = error
            else:
                result.record_action(hook_name, "success")
        if pending_error is not None:
            raise pending_error
