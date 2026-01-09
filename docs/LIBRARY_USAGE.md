# Quivra Library Usage Guide

This guide explains how to use Quivra as a Python library in your own applications, distinct from the CLI. This allows you to integrate data quality checks directly into your ETL pipelines, notebooks, or services.

## Table of Contents
1. [Quick Start (High-Level API)](#quick-start-high-level-api)
2. [Core Components (Low-Level API)](#core-components-low-level-api)
    - [Configuration Loading](#configuration-loading)
    - [Data Ingestion](#data-ingestion)
    - [Running Checks](#running-checks)
3. [Runtime Features](#runtime-features)
    - [Cancellation](#cancellation)
    - [Timeouts](#timeouts)
    - [Progress Reporting](#progress-reporting)
    - [Retry Logic](#retry-logic)
4. [Handling Results](#handling-results)

---

## Quick Start (High-Level API)

The easiest way to run Quivra programmatically is using `PipelineExecutor`. This orchestrates the entire process: loading data, verifying dependencies, and running all analysis tasks defined in your configuration.

```python
from pathlib import Path
from quivra.config import ConfigLoader
from quivra.pipeline_executor import PipelineExecutor
from quivra.results import ExecutionStatus

# 1. Load Configuration
loader = ConfigLoader()
config = loader.load_configs([Path("quivra.yaml")])

# 2. Execute Pipeline
executor = PipelineExecutor()
result = executor.execute(config)

# 3. Check Results
if result.status == ExecutionStatus.SUCCESS:
    print("All checks passed!")
else:
    print(f"Pipeline failed: {result.status}")
    for task_res in result.tasks:
        if not task_res.is_success:
            print(f"Task '{task_res.task_name}' failed: {task_res.error}")
```

### Advanced Execution Options

You can inject runtime controls directly into the `execute` method:

```python
from quivra.timeout import TimeoutContext
from quivra.cancellation import CancellationToken

token = CancellationToken()
timeout = TimeoutContext(seconds=300)  # 5 minute timeout

result = executor.execute(
    config,
    cancellation_token=token,
    timeout_ctx=timeout
)
```

---

## Core Components (Low-Level API)

For fine-grained control (e.g., checking only one specific dataframe, or running custom logic between steps), you can use the low-level components.

### Configuration Loading

Use `ConfigLoader` to parse and validate YAML configuration files into Python objects.

```python
from quivra.config import ConfigLoader
from pathlib import Path

loader = ConfigLoader()
# Supports loading single or multiple files (merged)
config = loader.load_configs([Path("base.yaml"), Path("overrides.yaml")])
```

### Data Ingestion

Use `load_source` to load a data source definition into a Polars `LazyFrame`.

```python
from quivra.ingest import load_source

source_def = config.sources[0]  # Get first source from config

# Returns a polars.LazyFrame
df = load_source(source_def)

# You can now manipulate df using standard Polars API
print(df.collect().head())
```

### Running Checks

To run a specific validation task against a dataframe, use `run_analysis_task`. Note that you must provide the `scope_iterator` manually if creating a custom pipeline.

```python
from quivra.evaluator import run_analysis_task
from quivra.scopes.strategies import get_scope

task = config.validate[0]  # Get first validation task

# 1. Prepare Scope Iterator (defines how to slice the data)
scope_strategy = get_scope(task.scope)
avail_cols = df.collect_schema().names()
scope_opts = scope_strategy.get_validated_options(task, avail_cols)

scope_iterator = scope_strategy.generate_slices(
    dataset=df, 
    task_config=task, 
    options=scope_opts
)

# 2. Run Analysis
results, exit_code, violations = run_analysis_task(
    task_config=task,
    input_data_context=df,
    scope_iterator=scope_iterator
)

print(f"Generated {len(results)} metrics. Found {len(violations)} violations.")
```

---

## Runtime Features

### Cancellation

Quivra provides cooperative cancellation via `CancellationToken`. Pass this to long-running functions to allow aborting the operation.

```python
from quivra.cancellation import CancellationToken
import threading
import time

token = CancellationToken()

def run_job():
    try:
        executor.execute(config, cancellation_token=token)
    except Exception as e:
        print(f"Stopped: {e}")

# Start job
t = threading.Thread(target=run_job)
t.start()

# Cancel after 10 seconds
time.sleep(10)
token.cancel()
t.join()
```

### Timeouts

Use `TimeoutContext` to enforce strict time limits.

```python
from quivra.timeout import TimeoutContext

# Limit execution to 60 seconds
with TimeoutContext(60) as ctx:
    executor.execute(config, timeout_ctx=ctx)
```

### Progress Reporting

Progress reporting works via callback functions.
> **Note:** Currently, `PipelineExecutor` does not expose progress callbacks. To monitor progress, you must use the Low-Level API components (`load_source`, `run_analysis_task`).

```python
def my_progress(current, total, message=None):
    if total:
        print(f"{current}/{total} ({current/total:.1%}) - {message}")
    else:
        print(f"{current} items processed...")

# Pass to low-level functions
df = load_source(source_def, on_progress=my_progress)
run_analysis_task(task, df, iterator, on_progress=my_progress)
```

### Retry Logic

Configure `RetryPolicy` to handle transient failures (network glitches, remote file locks).

```python
from quivra.retry import RetryPolicy

policy = RetryPolicy(
    max_attempts=5,
    initial_delay=1.0,  # seconds
    backoff_factor=2.0
)

# Pass to executor
executor.execute(config, retry_policy=policy)
```

---

## Handling Results

### RunResult (Pipeline Executor)
The `PipelineExecutor.execute()` method returns a `RunResult` object:

- `status`: `ExecutionStatus` (SUCCESS, FAILURE, PARTIAL, SKIPPED)
- `tasks`: List of `TaskResult`
- `global_errors`: List of strings (errors unrelated to specific tasks)
- `start_time` / `end_time`: Unix timestamps

### MetricResult (Low Level)
`run_analysis_task` returns a list of dictionaries representing metric results. Common keys:

- `metric`: string (Name of the metric)
- `column`: string (Column name, or None for table-level)
- `value`: any (The metric result)
- `timestamp`: datetime
- `tags`: dict (Metadata)
