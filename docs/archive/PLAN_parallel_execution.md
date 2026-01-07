# Design: Parallel Execution

**Status**: Draft  
**Priority**: Should  
**Complexity**: High  
**Author**: Quivra Team  
**Created**: 2026-01-05  

---

## 1. Problem Statement

Quivra currently executes all operations sequentially:

1. **Slow multi-source validation** - Loading 10 sources happens one at a time
2. **Underutilized cores** - Modern machines have 8+ cores; Quivra uses 1
3. **I/O bound waiting** - While waiting for S3, could be processing local files
4. **Large dataset bottleneck** - Single-threaded metric evaluation is slow
5. **No scalability story** - Can't leverage distributed compute

## 2. Goals

- **G1**: Parallel file loading for multiple sources
- **G2**: Parallel metric evaluation (configurable concurrency)
- **G3**: Parallel cross-table validation
- **G4**: Maintain deterministic result ordering
- **G5**: Support concurrency limits to prevent resource exhaustion

## 3. Non-Goals

- **NG1**: Distributed execution (Spark, Dask) - separate feature
- **NG2**: GPU acceleration
- **NG3**: Async database connection pooling

## 4. Technical Design

### 4.1 Parallelization Strategy

We'll use Python's `concurrent.futures` for thread and process-based parallelism:

| Operation | Strategy | Rationale |
|-----------|----------|-----------|
| File loading | ThreadPool | I/O-bound, GIL-friendly |
| Remote fetches | ThreadPool | Network I/O, high latency |
| Metric evaluation | ProcessPool | CPU-bound, needs GIL bypass |
| Cross-table joins | ThreadPool | Polars handles internal parallelism |

### 4.2 Architecture Overview

```
┌─────────────────────────────────────────────────────────────┐
│                    ExecutionManager                         │
│  ┌─────────────────────────────────────────────────────────┐ │
│  │  - max_workers: int                                     │ │
│  │  - strategy: "thread" | "process" | "auto"              │ │
│  │  - executor: ThreadPoolExecutor | ProcessPoolExecutor   │ │
│  └─────────────────────────────────────────────────────────┘ │
│                            ↓                                 │
│  ┌─────────────────┐  ┌─────────────────┐  ┌──────────────┐ │
│  │ SourceLoader    │  │ MetricEvaluator │  │ JoinExecutor │ │
│  │ (parallel I/O)  │  │ (parallel CPU)  │  │ (parallel)   │ │
│  └─────────────────┘  └─────────────────┘  └──────────────┘ │
└─────────────────────────────────────────────────────────────┘
```

### 4.3 Configuration Schema

```yaml
# quivra.yaml
runtime:
  parallel:
    enabled: true
    
    # Source loading
    source_workers: 4  # Parallel file loads
    
    # Metric evaluation
    metric_workers: auto  # "auto" = CPU count, or explicit number
    metric_strategy: process  # thread | process | auto
    
    # Cross-table operations
    join_workers: 2
```

### 4.4 Core Components

#### 4.4.1 ExecutionManager

```python
# src/quivra/parallel.py

from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor, Future
from concurrent.futures import as_completed
from typing import Callable, TypeVar, Iterable, List
import os

T = TypeVar("T")
R = TypeVar("R")

class ExecutionManager:
    """Manages parallel execution of operations."""
    
    def __init__(
        self,
        max_workers: int | None = None,
        strategy: str = "auto",
    ):
        self.max_workers = max_workers or os.cpu_count() or 4
        self.strategy = strategy
    
    def _get_executor(self, operation_type: str):
        """Get appropriate executor for operation type."""
        if self.strategy == "thread" or operation_type == "io":
            return ThreadPoolExecutor(max_workers=self.max_workers)
        elif self.strategy == "process" or operation_type == "cpu":
            return ProcessPoolExecutor(max_workers=self.max_workers)
        else:  # auto
            return ThreadPoolExecutor(max_workers=self.max_workers)
    
    def map_parallel(
        self,
        func: Callable[[T], R],
        items: Iterable[T],
        operation_type: str = "io",
        ordered: bool = True,
    ) -> List[R]:
        """Execute function on items in parallel, return results."""
        items_list = list(items)
        
        if len(items_list) <= 1:
            return [func(item) for item in items_list]
        
        with self._get_executor(operation_type) as executor:
            if ordered:
                # Maintain order
                futures = [executor.submit(func, item) for item in items_list]
                return [f.result() for f in futures]
            else:
                # Return as completed
                future_to_item = {
                    executor.submit(func, item): i
                    for i, item in enumerate(items_list)
                }
                results = [None] * len(items_list)
                for future in as_completed(future_to_item):
                    idx = future_to_item[future]
                    results[idx] = future.result()
                return results
    
    def map_with_progress(
        self,
        func: Callable[[T], R],
        items: Iterable[T],
        operation_type: str = "io",
        progress_callback: Callable[[int, int], None] | None = None,
    ) -> List[R]:
        """Execute with progress updates."""
        items_list = list(items)
        total = len(items_list)
        results = [None] * total
        completed = 0
        
        with self._get_executor(operation_type) as executor:
            future_to_idx = {
                executor.submit(func, item): i
                for i, item in enumerate(items_list)
            }
            
            for future in as_completed(future_to_idx):
                idx = future_to_idx[future]
                results[idx] = future.result()
                completed += 1
                if progress_callback:
                    progress_callback(completed, total)
        
        return results
```

#### 4.4.2 Parallel Source Loading

```python
# src/quivra/ingest/parallel.py

from quivra.parallel import ExecutionManager
from quivra.ingest.loaders import load_file

def load_sources_parallel(
    sources: List[SourceConfig],
    max_workers: int = 4,
) -> Dict[str, pl.LazyFrame]:
    """Load multiple sources in parallel."""
    
    executor = ExecutionManager(max_workers=max_workers, strategy="thread")
    
    def load_source(source: SourceConfig) -> tuple[str, pl.LazyFrame]:
        df = load_file(source.path, source.options)
        return (source.name, df)
    
    results = executor.map_parallel(load_source, sources, operation_type="io")
    return dict(results)
```

#### 4.4.3 Parallel Metric Evaluation

```python
# src/quivra/evaluator.py

from quivra.parallel import ExecutionManager

def evaluate_metrics_parallel(
    df: pl.LazyFrame,
    metrics: List[Metric],
    max_workers: int | None = None,
) -> List[MetricResult]:
    """Evaluate metrics in parallel using processes."""
    
    # Collect the dataframe once for sharing
    collected_df = df.collect()
    
    executor = ExecutionManager(
        max_workers=max_workers,
        strategy="process",
    )
    
    def evaluate_one(metric: Metric) -> MetricResult:
        return metric.evaluate(collected_df)
    
    return executor.map_parallel(
        evaluate_one,
        metrics,
        operation_type="cpu",
        ordered=True,  # Maintain metric order in results
    )
```

### 4.5 Thread Safety Considerations

| Component | Thread-Safe? | Notes |
|-----------|--------------|-------|
| Polars LazyFrame | ✅ Yes | Designed for parallel use |
| Polars DataFrame | ✅ Yes | Immutable, safe to share |
| Config objects | ✅ Yes | Frozen Pydantic models |
| Result collection | ⚠️ Care needed | Use thread-safe append |
| Progress updates | ⚠️ Care needed | Use atomic counter |

### 4.6 Process Pool Serialization

For process-based parallelism, we need to ensure metrics are picklable:

```python
# src/quivra/metrics/base.py

class Metric:
    """Base metric class - must be picklable for process pool."""
    
    def __reduce__(self):
        """Support pickling for process pool execution."""
        return (
            self.__class__,
            (self.name, self.params),
        )
```

### 4.7 CLI Integration

```bash
# Default: auto-detect parallelism
quivra run config.yaml

# Explicit worker counts
quivra run config.yaml --workers 8

# Disable parallelism (debugging)
quivra run config.yaml --workers 1
```

### 4.8 Performance Tuning

| Dataset Size | Recommended Workers | Notes |
|--------------|---------------------|-------|
| < 1M rows | 1-2 | Parallelism overhead > benefit |
| 1M-10M rows | 4-8 | Sweet spot for most machines |
| > 10M rows | CPU count | Max parallelism beneficial |

## 5. Implementation Plan

### Phase 1: Core Infrastructure (Must)
1. Create `src/quivra/parallel.py` with ExecutionManager
2. Add `runtime.parallel` config schema
3. Add `--workers` CLI flag

### Phase 2: Parallel Source Loading (Should)
4. Integrate parallel loading in ingest module
5. Add per-source error handling
6. Test with multiple file formats

### Phase 3: Parallel Metric Evaluation (Should)
7. Make metrics picklable for ProcessPool
8. Integrate with evaluator
9. Maintain result ordering

### Phase 4: Progress Integration (Should)
10. Integrate parallel execution with progress bars
11. Show per-source and per-metric progress

### Phase 5: Cross-Table Parallelism (Could)
12. Parallelize cross-table joins
13. Handle dependency ordering

## 6. Testing Strategy

### Unit Tests
- Test ExecutionManager with mock functions
- Test ordered vs unordered results
- Test error propagation from workers

### Integration Tests
- Test parallel loading of multiple sources
- Test parallel metric evaluation
- Benchmark parallel vs sequential

### Stress Tests
- Test with high worker counts
- Test resource cleanup on error
- Test memory usage with many workers

## 7. Risks & Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| Process pool serialization failures | High | Test all metrics are picklable |
| Memory explosion with many workers | High | Add memory monitoring, limit workers |
| Non-deterministic result order | Medium | Always return ordered results |
| Debugging difficulty | Medium | Support --workers 1 for sequential |

## 8. Benchmarks

Expected performance improvements:

| Operation | Sequential | 4 Workers | Speedup |
|-----------|------------|-----------|---------|
| Load 4 S3 files | 40s | 12s | 3.3x |
| 20 metrics on 10M rows | 30s | 10s | 3.0x |
| 3 cross-table joins | 15s | 8s | 1.9x |

---

## Tasks

| ID | Task | Complexity | Priority |
|----|------|------------|----------|
| 17.4.1 | Create `src/quivra/parallel.py` with ExecutionManager | Medium | Must |
| 17.4.2 | Implement ThreadPoolExecutor wrapper for I/O ops | Low | Must |
| 17.4.3 | Implement ProcessPoolExecutor wrapper for CPU ops | Medium | Should |
| 17.4.4 | Add `runtime.parallel` config schema | Low | Must |
| 17.4.5 | Add `--workers` CLI flag | Low | Must |
| 17.4.6 | Integrate parallel source loading in ingest | Medium | Should |
| 17.4.7 | Add per-source error handling in parallel mode | Medium | Should |
| 17.4.8 | Make all metrics picklable for ProcessPool | Medium | Should |
| 17.4.9 | Integrate parallel metric evaluation | Medium | Should |
| 17.4.10 | Maintain deterministic result ordering | Low | Must |
| 17.4.11 | Integrate with progress indicators | Medium | Should |
| 17.4.12 | Add parallel cross-table join support | High | Could |
| 17.4.13 | Add memory monitoring for parallel execution | Medium | Could |
| 17.4.14 | Write unit tests for ExecutionManager | Medium | Must |
| 17.4.15 | Write benchmark tests comparing parallel vs sequential | Medium | Should |
| 17.4.16 | Document parallel execution configuration | Low | Should |
