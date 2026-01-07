# Plan: Graceful Degradation (Task 17.17)

## Problem
Currently, the `run_pipeline` function returns a tuple `(pl.DataFrame, ExitCode, list[ThresholdViolation])`. This has several limitations:
1.  **Rigidity**: Adding new return metadata (e.g., partial errors, task durations) requires changing the signature.
2.  **Information Loss**: We flatten results into a DataFrame immediately, losing structure (e.g., which specific task produced which rows, exactly why a task failed vs skipped).
3.  **Error Handling**: The current "exit code" approach is binary/global. We need detailed per-task status (Success, Failure, Skipped, Partial) to allow "graceful degradation" where some tasks fail but the pipeline continues.

## Goals
1.  Introduce structured result objects (`RunResult`, `TaskResult`, `SourceResult`) to encapsulate execution outcomes.
2.  Replace the tuple return of `run_pipeline` with `RunResult`.
3.  Implement `DegradationMode` to control behavior (e.g., `FAIL_FAST` vs `ALLOW_PARTIAL`).

## Architecture

### 1. Data Models (`src/quivra/models.py` or `src/quivra/results.py`)

```python
class ExecutionStatus(str, Enum):
    SUCCESS = "success"
    FAILURE = "failure"
    PARTIAL = "partial"  # e.g., some metrics failed, others passed
    SKIPPED = "skipped"
    CANCELLED = "cancelled"

@dataclass
class MetricResult:
    # Existing metric result structure, maybe wrapped
    name: str
    value: Any
    status: ExecutionStatus
    error: Optional[str] = None
    metadata: dict = field(default_factory=dict)

@dataclass
class TaskResult:
    task_name: str
    status: ExecutionStatus
    metrics: list[MetricResult]
    error: Optional[str] = None
    duration: float = 0.0

@dataclass
class RunResult:
    status: ExecutionStatus
    tasks: list[TaskResult]
    global_errors: list[str]
    start_time: float
    end_time: float
    
    @property
    def metrics_dataframe(self) -> pl.DataFrame:
        """Helper to convert structured results back to flat DataFrame for existing consumers"""
        # ... logic to flatten ...
    
    @property
    def exit_code(self) -> int:
        """Derive CLI exit code from status"""
```

### 2. Logic Changes (`src/quivra/cli/main.py` -> `src/quivra/executor.py`)
Encapsulate the loop in `run_pipeline` into a `PipelineExecutor` (or similar) or just refactor `run_pipeline` to use these classes.

*   **Degradation Mode**:
    *   `STRICT`: Any error (source or metric) stops execution immediately (Fail Fast).
    *   `PARTIAL` (Default): Continue if a task fails. Aggregate errors.

### Implementation Steps
1.  Define Models (Enum, Dataclasses).
2.  Refactor `run_analysis_task` to return `TaskResult`.
3.  Refactor `run_pipeline` to accumulate `TaskResult`s into `RunResult`.
4.  Update CLI `main()` to render outputs from `RunResult`.

## Impact Analysis
*   **Breaking Change**: `run_pipeline` signature changes. Tests calling it must be updated.
*   **CLI Output**: Needs to adapt to print from `RunResult`.
*   **Formatters**: JSON/Markdown formatters will need to handle `RunResult` (or we convert `RunResult` to the old list format for compatibility initially).

