# Quivra Library Usage Guide

This guide explains how to use Quivra as a Python library in your own applications, rather than via the CLI.

## Table of Contents
1. [Cancellation Support](#cancellation-support)
2. [Progress Reporting](#progress-reporting)
3. [Timeout Management](#timeout-management)

---

## Cancellation Support

Quivra provides a cooperative cancellation mechanism using `CancellationToken`. This allows you to gracefully stop long-running operations like data ingestion or metric evaluation.

### Basic Usage

```python
from quivra.cancellation import CancellationToken
from quivra.ingest import build_dataset
from quivra.evaluator import run_analysis_task
import threading
import time

# Create a token
token = CancellationToken()

# Pass it to Quivra functions
# ... setup config ...

def run_pipeline():
    try:
        # Ingestion
        df = build_dataset(
            source_def, 
            cancellation_token=token
        )
        
        # Evaluation
        results = run_analysis_task(
            task_def, 
            df, 
            cancellation_token=token
        )
    except OperationCancelledError:
        print("Pipeline was cancelled!")

# Run in a thread
t = threading.Thread(target=run_pipeline)
t.start()

# Cancel after 5 seconds
time.sleep(5)
token.cancel()
t.join()
```

### Checking Cancellation

If you are implementing custom metrics or view strategies, you can check for cancellation:

```python
def my_custom_metric(data, cancellation_token=None):
    for chunk in data:
        if cancellation_token and cancellation_token.is_cancelled:
            return  # or raise OperationCancelledError
        # process chunk
```

---

## Progress Reporting

Quivra supports progress reporting via a callback protocol. You can provide a function that receives `(current, total)` updates.

### Protocol

```python
from typing import Protocol

class ProgressCallback(Protocol):
    def __call__(self, current: int, total: int | None = None, message: str | None = None) -> None:
        ...
```

### Usage

```python
from quivra.ingest import build_dataset

def my_progress_handler(current, total, message=None):
    percent = (current / total * 100) if total else 0
    print(f"Progress: {percent:.1f}% - {message}")

# Pass the callback to library functions
df = build_dataset(
    source_def,
    on_progress=my_progress_handler
)
```

### Integration with TQDM

```python
from tqdm import tqdm

with tqdm(total=100) as pbar:
    def update_tqdm(current, total, message=None):
        if total:
            pbar.total = total
        pbar.n = current
        if message:
            pbar.set_description(message)
        pbar.refresh()

    run_analysis_task(..., on_progress=update_tqdm)
```

---

## Timeout Management

You can enforce time limits on operations using `TimeoutContext`.

### Basic Usage

```python
from quivra.timeout import TimeoutContext

# Create a context with a 30-second limit
timeout_ctx = TimeoutContext(seconds=30.0)

with timeout_ctx:
    try:
        run_analysis_task(..., timeout_context=timeout_ctx)
    except TimeoutExpiredError:
        print("Operation timed out!")
```

### Nested Timeouts

Timeouts can be nested. The inner context will respect the tighter deadline (either its own or the parent's remaining time).

```python
global_timeout = TimeoutContext(60)

with global_timeout:
    # This operation has 10 seconds, but must also finish within global_timeout
    local_timeout = TimeoutContext(10) 
    with local_timeout:
        do_something(timeout_context=local_timeout)
```

---

## Retry Logic

Quivra provides configurable retry logic for transient failures (networking, temporary file locks, etc.).

### Usage via `RetryPolicy`

You can configure a `RetryPolicy` and pass it to the pipeline executor or ingestion functions.

```python
from quivra.retry import RetryPolicy
from quivra.pipeline_executor import PipelineExecutor

# Configure policy
policy = RetryPolicy(
    max_attempts=5,
    initial_delay=2.0,
    backoff_factor=1.5,
    jitter=True
)

# Execute pipeline with policy
executor = PipelineExecutor()
results, status, violations = executor.execute(
    config,
    retry_policy=policy
)
```

The policy applies primarily to:
- Remote file ingestion (HTTP/S, S3, etc.)
- Database connections (if plugins support it)
- Transient IO errors during loading

### Decorator Usage

You can also use the retry logic in your own custom code extensions:

```python
from quivra.retry import retry_with_policy, RetryPolicy

policy = RetryPolicy(max_attempts=3)

@retry_with_policy(policy)
def fetch_external_data(url):
    # ... logic that might fail ...
    pass
```
