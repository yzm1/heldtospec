# Plan: Event Hooks & Middleware (Phase 23.5)

## Goal
Implement a hook system that allows external plugins or internal modules to intercept pipeline events. This enables custom validation, result enrichment, external notifications, and detailed telemetry without modifying core logic.

## Architecture

### 1. Hook Interface
We will define an abstract base class `PipelineHook` in `src/quivra/hooks/base.py`.

```python
class PipelineHook:
    def on_pipeline_start(self, config: RootConfig) -> None: ...
    def on_data_source_loaded(self, name: str, lf: pl.LazyFrame) -> None: ...
    def on_task_start(self, task: AnalysisTask) -> None: ...
    def on_task_success(self, task: AnalysisTask, result: TaskResult) -> None: ...
    def on_task_error(self, task: AnalysisTask, error: Exception) -> None: ...
    def on_pipeline_end(self, result: RunResult) -> None: ...
```

### 2. Registry
`src/quivra/hooks/registry.py` will load hooks from:
1.  Result of `entry_points(group="quivra.hooks")`.
2.  Configuration (if specific hooks need to be enabled/disabled via yaml - initially we'll load all installed hooks or rely on their internal "enabled" logic).

### 3. Pipeline Integration
`PipelineExecutor` will hold a list of active hooks.
- **Start**: `execute()` calls `on_pipeline_start()`.
- **Data Source**: Inside data source loop.
- **Task**: Inside task execution loop.
- **End**: At return of `execute()`.

### 4. Configuration
Hooks might need config. We can add a `hooks` section to `RootConfig` later, but for now, plugins are "installed = active".

## Tasks

- [ ] Create `src/quivra/hooks` module and `base.py`.
- [ ] Create `registry.py` with entry point loading (`quivra.hooks`).
- [ ] Update `PipelineExecutor` to load and notify hooks.
- [ ] Add `HookManager` to handle safe execution (catching exceptions in hooks so they don't crash pipeline).
- [ ] Document in `docs/PLUGINS.md`.

## Implications
- **Performance**: Hooks run synchronously. Slow hooks slow down the pipeline.
- **Safety**: Hook errors should be logged but (usually) shouldn't crash the run.

## Next Steps
1.  Implement backend.
2.  Wire into `PipelineExecutor`.
3.  Test with a dummy hook.
