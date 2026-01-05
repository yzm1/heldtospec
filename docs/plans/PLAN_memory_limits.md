# Design: Memory Limits and Budgets

**Status**: Draft  
**Priority**: Could  
**Complexity**: High  
**Author**: Quivra Team  
**Created**: 2026-01-05  

---

## 1. Problem Statement

Quivra has no memory management or limits:

1. **OOM crashes** - Large datasets can exhaust system memory
2. **Container kills** - Kubernetes/Docker kill processes exceeding limits
3. **No early warning** - No indication before memory exhaustion
4. **Unpredictable behavior** - Same config may work or fail based on data size
5. **No swap avoidance** - Can cause system slowdown by swapping

## 2. Goals

- **G1**: Configurable memory budget with warning thresholds
- **G2**: Early abort when memory limit would be exceeded
- **G3**: Memory usage estimation before loading data
- **G4**: Memory monitoring during execution
- **G5**: Integration with Polars streaming for memory-constrained environments

## 3. Non-Goals

- **NG1**: GPU memory management
- **NG2**: Distributed memory coordination
- **NG3**: Memory profiling/optimization suggestions

## 4. Technical Design

### 4.1 Memory Budget Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    MemoryManager                            │
│  ┌─────────────────────────────────────────────────────────┐ │
│  │  - budget_bytes: int                                    │ │
│  │  - warning_threshold: float (0.8)                       │ │
│  │  - current_usage: int                                   │ │
│  └─────────────────────────────────────────────────────────┘ │
│                            ↓                                 │
│  ┌─────────────────┐  ┌─────────────────┐  ┌──────────────┐ │
│  │ MemoryEstimator │  │ MemoryMonitor   │  │ MemoryGuard  │ │
│  │ (pre-execution) │  │ (during exec)   │  │ (limits)     │ │
│  └─────────────────┘  └─────────────────┘  └──────────────┘ │
└─────────────────────────────────────────────────────────────┘
```

### 4.2 Configuration Schema

```yaml
# quivra.yaml
runtime:
  memory:
    # Hard limit (abort if exceeded)
    limit: 8GB  # Supports KB, MB, GB, TB
    
    # Soft limit (warning threshold)
    warning_threshold: 0.8  # 80% of limit
    
    # Pre-flight estimation
    estimate_before_load: true
    
    # Action on limit hit
    on_limit_exceeded: abort  # abort | sample | stream
    
    # Enable Polars streaming for large data
    enable_streaming: auto  # auto | true | false
```

### 4.3 Core Components

#### 4.3.1 MemoryConfig

```python
# src/quivra/memory.py

import re
from dataclasses import dataclass
from enum import Enum
from typing import Optional
import psutil

class LimitAction(Enum):
    ABORT = "abort"
    SAMPLE = "sample"
    STREAM = "stream"

@dataclass
class MemoryConfig:
    """Memory configuration."""
    
    limit_bytes: Optional[int] = None
    warning_threshold: float = 0.8
    estimate_before_load: bool = True
    on_limit_exceeded: LimitAction = LimitAction.ABORT
    enable_streaming: str = "auto"  # auto, true, false
    
    @classmethod
    def from_config(cls, config: dict) -> "MemoryConfig":
        memory = config.get("runtime", {}).get("memory", {})
        
        limit_str = memory.get("limit")
        limit_bytes = parse_size(limit_str) if limit_str else None
        
        return cls(
            limit_bytes=limit_bytes,
            warning_threshold=memory.get("warning_threshold", 0.8),
            estimate_before_load=memory.get("estimate_before_load", True),
            on_limit_exceeded=LimitAction(memory.get("on_limit_exceeded", "abort")),
            enable_streaming=memory.get("enable_streaming", "auto"),
        )
    
    @property
    def effective_limit(self) -> int:
        """Get effective limit (configured or system)."""
        if self.limit_bytes:
            return self.limit_bytes
        # Default to 80% of available memory
        return int(psutil.virtual_memory().available * 0.8)


def parse_size(size_str: str) -> int:
    """Parse size string like '8GB' to bytes."""
    match = re.match(r"^(\d+(?:\.\d+)?)\s*(KB|MB|GB|TB)?$", size_str.upper())
    if not match:
        raise ValueError(f"Invalid size format: {size_str}")
    
    value = float(match.group(1))
    unit = match.group(2) or "B"
    
    multipliers = {
        "B": 1,
        "KB": 1024,
        "MB": 1024**2,
        "GB": 1024**3,
        "TB": 1024**4,
    }
    
    return int(value * multipliers[unit])
```

#### 4.3.2 MemoryEstimator

```python
# src/quivra/memory.py (continued)

import polars as pl
from pathlib import Path

class MemoryEstimator:
    """Estimates memory requirements for data loading."""
    
    # Polars type to approximate bytes per value
    TYPE_SIZES = {
        pl.Int8: 1,
        pl.Int16: 2,
        pl.Int32: 4,
        pl.Int64: 8,
        pl.UInt8: 1,
        pl.UInt16: 2,
        pl.UInt32: 4,
        pl.UInt64: 8,
        pl.Float32: 4,
        pl.Float64: 8,
        pl.Boolean: 1,
        pl.Date: 4,
        pl.Datetime: 8,
        pl.Utf8: 50,  # Average string length estimate
        pl.String: 50,
        pl.Binary: 100,
    }
    
    def estimate_from_schema(
        self,
        schema: dict[str, pl.DataType],
        row_count: int,
    ) -> int:
        """Estimate memory from schema and row count."""
        total = 0
        for col_name, dtype in schema.items():
            # Get base type for parameterized types
            base_type = type(dtype) if hasattr(dtype, '__class__') else dtype
            size_per_value = self.TYPE_SIZES.get(base_type, 8)
            total += size_per_value * row_count
        
        # Add overhead for Polars internal structures (~20%)
        return int(total * 1.2)
    
    def estimate_from_file(self, path: str) -> int:
        """Estimate memory from file size and format."""
        file_path = Path(path)
        file_size = file_path.stat().st_size
        
        # Expansion factors (compressed → in-memory)
        extension = file_path.suffix.lower()
        expansion_factors = {
            ".parquet": 3.0,  # Typically 3x expansion
            ".csv": 1.5,     # Some overhead for parsing
            ".json": 2.0,    # JSON is verbose
            ".arrow": 1.0,   # Already in-memory format
            ".feather": 1.0,
        }
        
        factor = expansion_factors.get(extension, 2.0)
        return int(file_size * factor)
    
    def estimate_combined(
        self,
        sources: list,  # List of source configs
    ) -> int:
        """Estimate total memory for all sources."""
        total = 0
        for source in sources:
            if hasattr(source, "path"):
                total += self.estimate_from_file(source.path)
        return total
```

#### 4.3.3 MemoryMonitor

```python
# src/quivra/memory.py (continued)

import threading
import time
import logging

log = logging.getLogger(__name__)

class MemoryMonitor:
    """Monitors memory usage during execution."""
    
    def __init__(self, config: MemoryConfig):
        self.config = config
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._peak_usage = 0
        self._warning_issued = False
    
    def start(self):
        """Start memory monitoring in background thread."""
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._monitor_loop, daemon=True)
        self._thread.start()
    
    def stop(self):
        """Stop memory monitoring."""
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=1.0)
    
    def _monitor_loop(self):
        """Background monitoring loop."""
        while not self._stop_event.is_set():
            current = self.get_current_usage()
            self._peak_usage = max(self._peak_usage, current)
            
            limit = self.config.effective_limit
            usage_ratio = current / limit
            
            # Check warning threshold
            if usage_ratio >= self.config.warning_threshold and not self._warning_issued:
                log.warning(
                    f"Memory usage at {usage_ratio:.0%} of limit "
                    f"({format_bytes(current)} / {format_bytes(limit)})"
                )
                self._warning_issued = True
            
            # Check hard limit
            if current >= limit:
                log.error(f"Memory limit exceeded: {format_bytes(current)}")
                if self.config.on_limit_exceeded == LimitAction.ABORT:
                    raise MemoryLimitExceeded(current, limit)
            
            time.sleep(1.0)  # Check every second
    
    @staticmethod
    def get_current_usage() -> int:
        """Get current process memory usage."""
        process = psutil.Process()
        return process.memory_info().rss
    
    @property
    def peak_usage(self) -> int:
        return self._peak_usage


class MemoryLimitExceeded(Exception):
    """Raised when memory limit is exceeded."""
    
    def __init__(self, current: int, limit: int):
        self.current = current
        self.limit = limit
        super().__init__(
            f"Memory limit exceeded: {format_bytes(current)} > {format_bytes(limit)}"
        )


def format_bytes(size: int) -> str:
    """Format bytes as human-readable string."""
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} PB"
```

#### 4.3.4 MemoryGuard Context Manager

```python
# src/quivra/memory.py (continued)

from contextlib import contextmanager

@contextmanager
def memory_guard(config: MemoryConfig):
    """Context manager for memory monitoring and limits."""
    
    if config.limit_bytes is None:
        # No limit configured, skip monitoring
        yield None
        return
    
    monitor = MemoryMonitor(config)
    monitor.start()
    
    try:
        yield monitor
    finally:
        monitor.stop()
        log.info(f"Peak memory usage: {format_bytes(monitor.peak_usage)}")
```

### 4.4 Integration with Data Loading

```python
# src/quivra/ingest/loaders.py

from quivra.memory import MemoryEstimator, MemoryConfig, MemoryLimitExceeded

def load_with_memory_check(
    path: str,
    memory_config: MemoryConfig,
) -> pl.LazyFrame:
    """Load data with memory pre-check."""
    
    estimator = MemoryEstimator()
    
    if memory_config.estimate_before_load:
        estimated = estimator.estimate_from_file(path)
        limit = memory_config.effective_limit
        
        if estimated > limit:
            if memory_config.on_limit_exceeded == LimitAction.ABORT:
                raise MemoryLimitExceeded(estimated, limit)
            
            elif memory_config.on_limit_exceeded == LimitAction.SAMPLE:
                # Calculate safe sample size
                safe_rows = calculate_safe_sample_size(path, limit)
                log.warning(
                    f"Estimated memory {format_bytes(estimated)} exceeds limit. "
                    f"Auto-sampling to {safe_rows:,} rows."
                )
                return pl.scan_parquet(path).head(safe_rows)
            
            elif memory_config.on_limit_exceeded == LimitAction.STREAM:
                log.warning(
                    f"Estimated memory {format_bytes(estimated)} exceeds limit. "
                    f"Enabling streaming mode."
                )
                # Return lazy frame for streaming evaluation
                return pl.scan_parquet(path)
    
    return pl.scan_parquet(path)
```

### 4.5 CLI Integration

```bash
# Use default memory management
quivra run config.yaml

# Set memory limit
quivra run config.yaml --memory-limit 4GB

# Disable memory checks
quivra run config.yaml --no-memory-check

# Show memory usage report
quivra run config.yaml --memory-report
```

### 4.6 Memory Report Output

```yaml
memory_report:
  limit: 8589934592  # 8 GB
  estimated_usage: 4294967296  # 4 GB
  peak_actual_usage: 3758096384  # 3.5 GB
  utilization: 0.44  # 44% of limit
  warning_issued: false
  sources:
    - name: users
      estimated_bytes: 2147483648
      actual_bytes: 1879048192
    - name: orders
      estimated_bytes: 2147483648
      actual_bytes: 1879048192
```

## 5. Implementation Plan

### Phase 1: Core Infrastructure (Must)
1. Create `src/quivra/memory.py` with MemoryConfig
2. Implement parse_size() for human-readable sizes
3. Implement get_current_usage() via psutil

### Phase 2: Estimation (Should)
4. Implement MemoryEstimator
5. Add schema-based estimation
6. Add file-based estimation

### Phase 3: Monitoring (Should)
7. Implement MemoryMonitor with background thread
8. Add warning threshold detection
9. Add limit exceeded handling

### Phase 4: Integration (Should)
10. Add memory_guard context manager
11. Integrate with data loading
12. Add CLI flags

### Phase 5: Reporting (Could)
13. Add memory usage to validation results
14. Generate memory report
15. Add --memory-report flag

## 6. Testing Strategy

### Unit Tests
- Test size parsing (parse_size)
- Test memory estimation
- Test monitor threshold detection

### Integration Tests
- Test with known-size datasets
- Test limit exceeded behavior
- Test sampling fallback

### Stress Tests
- Test near-limit scenarios
- Test monitor accuracy
- Test graceful degradation

## 7. Dependencies

```toml
# pyproject.toml
[project]
dependencies = [
    "psutil>=5.9.0",
    # ... existing deps
]
```

## 8. Risks & Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| Estimation inaccurate | Medium | Conservative estimates, actual monitoring |
| Monitor overhead | Low | 1-second polling, lightweight |
| Background thread complications | Low | Daemon thread, proper cleanup |

---

## Tasks

| ID | Task | Complexity | Priority |
|----|------|------------|----------|
| 17.10.1 | Create `src/quivra/memory.py` with MemoryConfig | Medium | Should |
| 17.10.2 | Implement parse_size() for human-readable sizes | Low | Must |
| 17.10.3 | Implement get_current_usage() via psutil | Low | Must |
| 17.10.4 | Implement MemoryEstimator class | Medium | Should |
| 17.10.5 | Add schema-based memory estimation | Medium | Should |
| 17.10.6 | Add file-based memory estimation | Low | Should |
| 17.10.7 | Implement MemoryMonitor with background thread | High | Should |
| 17.10.8 | Add warning threshold detection | Low | Should |
| 17.10.9 | Implement MemoryLimitExceeded exception | Low | Must |
| 17.10.10 | Implement memory_guard context manager | Medium | Should |
| 17.10.11 | Integrate memory checks with data loading | Medium | Should |
| 17.10.12 | Add `--memory-limit` CLI flag | Low | Should |
| 17.10.13 | Add `--no-memory-check` CLI flag | Low | Should |
| 17.10.14 | Add memory usage to validation results | Low | Could |
| 17.10.15 | Write unit tests for memory management | Medium | Must |
| 17.10.16 | Document memory configuration | Low | Should |
