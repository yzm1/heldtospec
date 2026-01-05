# Design: Progress Indicators

**Status**: Draft  
**Priority**: Must  
**Complexity**: Medium  
**Author**: Quivra Team  
**Created**: 2026-01-05  

---

## 1. Problem Statement

Quivra currently provides no visual feedback during long-running operations:

1. **Silent loading** - Users don't know if a 10GB file is loading or hung
2. **No metric progress** - During 100-metric validation, users see nothing until completion
3. **No ETA** - Users can't estimate when validation will complete
4. **CI/CD blindness** - No intermediate output for build logs
5. **Debugging difficulty** - Hard to identify which metric is slow

## 2. Goals

- **G1**: Show progress bars for file loading with size and speed
- **G2**: Show metric evaluation progress (X/Y metrics complete)
- **G3**: Show spinners for indeterminate operations (config parsing)
- **G4**: Support both TTY (interactive) and non-TTY (CI) modes
- **G5**: Integrate with `--quiet` flag to suppress progress output

## 3. Non-Goals

- **NG1**: GUI progress dialogs
- **NG2**: Web-based progress dashboards
- **NG3**: Multi-process progress aggregation (v2 scope)

## 4. Technical Design

### 4.1 Library Choice: Rich

We'll use the `rich` library for progress indicators:

- ✅ Already widely used in Python CLI tools
- ✅ Excellent TTY detection
- ✅ Beautiful, customizable progress bars
- ✅ Spinner support
- ✅ Graceful fallback in non-TTY environments
- ✅ Compatible with Polars (no conflicts)

### 4.2 Architecture Overview

```
┌─────────────────────────────────────────────────────────────┐
│                    ProgressManager                          │
│  ┌─────────────────────────────────────────────────────────┐ │
│  │  - console: rich.Console                                │ │
│  │  - enabled: bool (--quiet disables)                     │ │
│  │  - is_tty: bool (auto-detected)                         │ │
│  └─────────────────────────────────────────────────────────┘ │
│                            ↓                                 │
│  ┌─────────────────┐  ┌─────────────────┐  ┌──────────────┐ │
│  │ FileProgress    │  │ MetricProgress  │  │ Spinner      │ │
│  │ - bytes loaded  │  │ - current/total │  │ - message    │ │
│  │ - speed MB/s    │  │ - ETA           │  │ - status     │ │
│  └─────────────────┘  └─────────────────┘  └──────────────┘ │
└─────────────────────────────────────────────────────────────┘
```

### 4.3 Core Components

#### 4.3.1 ProgressManager

```python
# src/quivra/progress.py

from rich.console import Console
from rich.progress import (
    Progress, SpinnerColumn, BarColumn, TextColumn,
    TimeElapsedColumn, TimeRemainingColumn, TaskProgressColumn
)
from contextlib import contextmanager
from typing import Optional

class ProgressManager:
    """Centralized progress indicator management."""
    
    def __init__(self, quiet: bool = False, force_tty: bool = False):
        self.console = Console(force_terminal=force_tty if force_tty else None)
        self.enabled = not quiet and self.console.is_terminal
        self._progress: Optional[Progress] = None
    
    @contextmanager
    def file_loading(self, filename: str, total_bytes: Optional[int] = None):
        """Show progress for file loading."""
        if not self.enabled:
            yield None
            return
        
        with Progress(
            SpinnerColumn(),
            TextColumn("[bold blue]{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
            TextColumn("[dim]{task.fields[speed]}"),
            console=self.console,
            transient=True,
        ) as progress:
            task = progress.add_task(
                f"Loading {filename}",
                total=total_bytes or 100,
                speed="",
            )
            yield lambda bytes_read, speed: progress.update(
                task, completed=bytes_read, speed=f"{speed:.1f} MB/s"
            )
    
    @contextmanager
    def metrics_evaluation(self, total_metrics: int):
        """Show progress for metric evaluation."""
        if not self.enabled:
            yield lambda: None
            return
        
        with Progress(
            SpinnerColumn(),
            TextColumn("[bold green]{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
            TimeElapsedColumn(),
            TextColumn("ETA:"),
            TimeRemainingColumn(),
            console=self.console,
            transient=False,
        ) as progress:
            task = progress.add_task("Evaluating metrics", total=total_metrics)
            yield lambda name="": progress.update(
                task, advance=1, description=f"Evaluating: {name}" if name else "Evaluating metrics"
            )
    
    @contextmanager  
    def spinner(self, message: str):
        """Show spinner for indeterminate operations."""
        if not self.enabled:
            yield
            return
        
        with self.console.status(f"[bold blue]{message}...") as status:
            yield status
```

#### 4.3.2 Integration with Ingest

```python
# src/quivra/ingest/loaders.py

def load_file(path: str, progress: ProgressManager = None) -> pl.LazyFrame:
    with progress.file_loading(path, get_file_size(path)) as update:
        # For streaming reads, call update(bytes_read, speed) periodically
        df = pl.scan_parquet(path)
    return df
```

#### 4.3.3 Integration with Evaluator

```python
# src/quivra/evaluator.py

def evaluate_metrics(df, metrics, progress: ProgressManager = None):
    results = []
    with progress.metrics_evaluation(len(metrics)) as advance:
        for metric in metrics:
            result = metric.evaluate(df)
            results.append(result)
            advance(metric.name)
    return results
```

### 4.4 TTY vs Non-TTY Behavior

| Environment | Progress Bars | Spinners | Alternative |
|-------------|---------------|----------|-------------|
| Interactive terminal | ✅ Rich bars | ✅ Animated | N/A |
| Piped output | ❌ Hidden | ❌ Hidden | Simple text lines |
| CI/CD (no TTY) | ❌ Hidden | ❌ Hidden | Periodic status logs |
| `--progress` flag | ✅ Forced | ✅ Forced | N/A |

### 4.5 Non-TTY Fallback

When not in a TTY, emit simple log lines instead:

```
[INFO] Loading data/large.parquet (1.2 GB)...
[INFO] Loaded in 5.3s (226 MB/s)
[INFO] Evaluating 25 metrics...
[INFO] 10/25 metrics complete (40%)
[INFO] 25/25 metrics complete (100%)
```

### 4.6 CLI Integration

```bash
# Default: progress enabled in TTY, disabled in pipes
quivra run config.yaml

# Force quiet (no progress)
quivra run config.yaml --quiet

# Force progress even in pipes (for debugging)
quivra run config.yaml --progress
```

### 4.7 Configuration Options

```yaml
# quivra.yaml
runtime:
  progress:
    enabled: auto  # auto | true | false
    style: rich    # rich | simple
    refresh_rate: 10  # updates per second
```

## 5. Implementation Plan

### Phase 1: Core Progress Infrastructure (Must)
1. Add `rich` to dependencies
2. Create `src/quivra/progress.py` with `ProgressManager`
3. Add `--quiet` and `--progress` CLI flags

### Phase 2: File Loading Progress (Must)
4. Integrate with file loaders
5. Add file size detection for progress totals
6. Handle remote file progress (unknown size)

### Phase 3: Metric Evaluation Progress (Must)
7. Integrate with evaluator loop
8. Show current metric name
9. Calculate and display ETA

### Phase 4: Spinners (Should)
10. Add spinner for config parsing
11. Add spinner for schema inference
12. Add spinner for database connections

### Phase 5: Configuration (Should)
13. Add `runtime.progress` config options
14. Document in CONFIG_REFERENCE.md

## 6. Testing Strategy

### Unit Tests
- Test ProgressManager in quiet mode (no output)
- Test TTY detection logic
- Test progress callback invocation

### Integration Tests
- Mock Rich console for deterministic testing
- Verify progress output format
- Test --quiet flag suppression

### Manual Testing
- Run with large file, verify progress bar
- Run with many metrics, verify ETA
- Pipe output to file, verify no ANSI codes

## 7. Dependencies

```toml
# pyproject.toml
[project]
dependencies = [
    "rich>=13.0.0",
    # ... existing deps
]
```

## 8. Risks & Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| Rich adds dependency weight | Low | Rich is widely used, ~1MB, no sub-deps |
| Progress updates slow validation | Low | Rate-limit updates to 10Hz |
| TTY detection fails in edge cases | Low | Provide --progress override |

## 9. Open Questions

1. Should we show memory usage in progress bar?
2. Should we log progress to file for CI debugging?
3. Should we support custom progress themes?

---

## Tasks

| ID | Task | Complexity | Priority |
|----|------|------------|----------|
| 17.2.1 | Add `rich>=13.0.0` to dependencies | Low | Must |
| 17.2.2 | Create `src/quivra/progress.py` with ProgressManager | Medium | Must |
| 17.2.3 | Add `--quiet` flag to CLI | Low | Must |
| 17.2.4 | Add `--progress` flag to force progress in non-TTY | Low | Should |
| 17.2.5 | Integrate progress with file loading (ingest) | Medium | Must |
| 17.2.6 | Integrate progress with metric evaluation loop | Medium | Must |
| 17.2.7 | Add ETA calculation for metric progress | Low | Should |
| 17.2.8 | Add spinner for config parsing | Low | Should |
| 17.2.9 | Add spinner for schema inference | Low | Should |
| 17.2.10 | Implement non-TTY fallback (simple log lines) | Low | Should |
| 17.2.11 | Add `runtime.progress` config options | Low | Could |
| 17.2.12 | Write unit tests for ProgressManager | Medium | Must |
| 17.2.13 | Document progress behavior in CLI docs | Low | Should |
