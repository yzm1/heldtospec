# Design: Graceful Degradation

**Status**: Draft  
**Priority**: Should  
**Complexity**: High  
**Author**: Quivra Team  
**Created**: 2026-01-05  

---

## 1. Problem Statement

Quivra fails completely when partial errors occur:

1. **All-or-nothing** - One failed data source stops entire run
2. **One bad metric** - Single metric error fails the view
3. **No partial results** - Cannot get results for successful parts
4. **Missing skip logic** - Can't skip problematic sources
5. **Cascade failures** - One failure propagates everywhere

## 2. Goals

- **G1**: Continue processing when individual sources fail
- **G2**: Continue processing when individual metrics fail
- **G3**: Report partial results with clear failure markers
- **G4**: Configurable failure thresholds
- **G5**: Clear distinction between partial and complete failures

## 3. Non-Goals

- **NG1**: Automatic error recovery/retry (separate feature)
- **NG2**: Self-healing systems
- **NG3**: Complex dependency graphs

## 4. Technical Design

### 4.1 Degradation Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                  Graceful Degradation Flow                   │
│                                                              │
│  Source A ──→ View A ──→ Metrics ──→ Results (partial OK)   │
│      ✓                     ⚠ 1 failed                        │
│                                                              │
│  Source B ──→ FAILED ──→ Skip View B                        │
│      ✗                                                       │
│                                                              │
│  Source C ──→ View C ──→ Metrics ──→ Results (full)         │
│      ✓                     ✓ all passed                      │
│                                                              │
│  Final: 2/3 views processed, 1 skipped                      │
└─────────────────────────────────────────────────────────────┘
```

### 4.2 Degradation Modes

```python
from enum import Enum

class DegradationMode(Enum):
    STRICT = "strict"           # Fail on any error (current behavior)
    SKIP_SOURCES = "skip_sources"  # Skip failed sources, continue
    SKIP_METRICS = "skip_metrics"  # Skip failed metrics, continue
    BEST_EFFORT = "best_effort"    # Continue on all errors
```

### 4.3 Configuration Schema

```yaml
# quivra.yaml
runtime:
  degradation:
    mode: best_effort  # strict | skip_sources | skip_metrics | best_effort
    
    # Failure thresholds (abort if exceeded)
    thresholds:
      max_source_failures: 3      # Max failed sources before abort
      max_metric_failures: 10     # Max failed metrics before abort
      max_failure_percent: 50     # Max % failures before abort
    
    # Source-specific behavior
    sources:
      critical:
        - main_database  # These sources must succeed
      optional:
        - secondary_db   # These can fail gracefully

# View-level override
views:
  - name: critical_view
    degradation:
      mode: strict  # Override for this view
```

### 4.4 Core Components

#### 4.4.1 Execution Result Types

```python
# src/quivra/degradation/results.py

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional, List

class ExecutionStatus(Enum):
    SUCCESS = "success"
    PARTIAL = "partial"     # Some failures but continued
    SKIPPED = "skipped"     # Skipped due to dependency failure
    FAILED = "failed"       # Complete failure

@dataclass
class SourceResult:
    """Result of loading a data source."""
    name: str
    status: ExecutionStatus
    row_count: Optional[int] = None
    error: Optional[str] = None
    duration_ms: float = 0.0

@dataclass
class MetricResult:
    """Result of executing a metric."""
    name: str
    status: ExecutionStatus
    value: Optional[Any] = None
    error: Optional[str] = None
    duration_ms: float = 0.0

@dataclass
class ViewResult:
    """Result of processing a view."""
    name: str
    status: ExecutionStatus
    source_result: Optional[SourceResult] = None
    metric_results: List[MetricResult] = field(default_factory=list)
    error: Optional[str] = None
    
    @property
    def successful_metrics(self) -> int:
        return sum(1 for m in self.metric_results if m.status == ExecutionStatus.SUCCESS)
    
    @property
    def failed_metrics(self) -> int:
        return sum(1 for m in self.metric_results if m.status == ExecutionStatus.FAILED)

@dataclass
class RunResult:
    """Result of entire run."""
    status: ExecutionStatus
    views: List[ViewResult] = field(default_factory=list)
    
    @property
    def successful_views(self) -> int:
        return sum(1 for v in self.views if v.status == ExecutionStatus.SUCCESS)
    
    @property
    def partial_views(self) -> int:
        return sum(1 for v in self.views if v.status == ExecutionStatus.PARTIAL)
    
    @property
    def failed_views(self) -> int:
        return sum(1 for v in self.views if v.status == ExecutionStatus.FAILED)
    
    @property
    def skipped_views(self) -> int:
        return sum(1 for v in self.views if v.status == ExecutionStatus.SKIPPED)
```

#### 4.4.2 Degradation Controller

```python
# src/quivra/degradation/controller.py

from dataclasses import dataclass
from typing import List, Optional
import logging

logger = logging.getLogger(__name__)

@dataclass
class DegradationConfig:
    mode: DegradationMode = DegradationMode.STRICT
    max_source_failures: int = 3
    max_metric_failures: int = 10
    max_failure_percent: float = 50.0
    critical_sources: List[str] = field(default_factory=list)
    optional_sources: List[str] = field(default_factory=list)

class DegradationController:
    """Controls graceful degradation behavior."""
    
    def __init__(self, config: DegradationConfig):
        self.config = config
        self._source_failures = 0
        self._metric_failures = 0
        self._total_sources = 0
        self._total_metrics = 0
    
    def should_skip_source_error(self, source_name: str, error: Exception) -> bool:
        """Determine if we should skip this source error and continue."""
        if self.config.mode == DegradationMode.STRICT:
            return False
        
        # Critical sources always fail the run
        if source_name in self.config.critical_sources:
            logger.error(f"Critical source '{source_name}' failed: {error}")
            return False
        
        self._source_failures += 1
        
        # Check threshold
        if self._source_failures > self.config.max_source_failures:
            logger.error(f"Source failure threshold exceeded ({self._source_failures})")
            return False
        
        logger.warning(f"Skipping failed source '{source_name}': {error}")
        return True
    
    def should_skip_metric_error(self, metric_name: str, error: Exception) -> bool:
        """Determine if we should skip this metric error and continue."""
        if self.config.mode in (DegradationMode.STRICT, DegradationMode.SKIP_SOURCES):
            return False
        
        self._metric_failures += 1
        
        # Check threshold
        if self._metric_failures > self.config.max_metric_failures:
            logger.error(f"Metric failure threshold exceeded ({self._metric_failures})")
            return False
        
        logger.warning(f"Skipping failed metric '{metric_name}': {error}")
        return True
    
    def should_abort(self) -> bool:
        """Check if we should abort the entire run."""
        if self._total_sources == 0 and self._total_metrics == 0:
            return False
        
        total_items = self._total_sources + self._total_metrics
        total_failures = self._source_failures + self._metric_failures
        
        if total_items > 0:
            failure_percent = (total_failures / total_items) * 100
            if failure_percent > self.config.max_failure_percent:
                logger.error(f"Failure percent {failure_percent:.1f}% exceeds threshold")
                return True
        
        return False
    
    def record_source(self, success: bool):
        """Record a source execution."""
        self._total_sources += 1
        if not success:
            self._source_failures += 1
    
    def record_metric(self, success: bool):
        """Record a metric execution."""
        self._total_metrics += 1
        if not success:
            self._metric_failures += 1
    
    def get_summary(self) -> dict:
        """Get degradation summary."""
        return {
            "mode": self.config.mode.value,
            "source_failures": self._source_failures,
            "metric_failures": self._metric_failures,
            "total_sources": self._total_sources,
            "total_metrics": self._total_metrics,
            "aborted": self.should_abort(),
        }
```

#### 4.4.3 Resilient Executor

```python
# src/quivra/degradation/executor.py

from typing import Callable, TypeVar, Optional
import logging

T = TypeVar('T')
logger = logging.getLogger(__name__)

class ResilientExecutor:
    """Execute operations with graceful degradation."""
    
    def __init__(self, controller: DegradationController):
        self.controller = controller
    
    def execute_source(
        self,
        source_name: str,
        loader: Callable[[], T]
    ) -> SourceResult:
        """Execute a source load with degradation handling."""
        import time
        start = time.perf_counter()
        
        try:
            data = loader()
            duration = (time.perf_counter() - start) * 1000
            self.controller.record_source(True)
            
            return SourceResult(
                name=source_name,
                status=ExecutionStatus.SUCCESS,
                row_count=len(data) if hasattr(data, '__len__') else None,
                duration_ms=duration
            )
        except Exception as e:
            duration = (time.perf_counter() - start) * 1000
            
            if self.controller.should_skip_source_error(source_name, e):
                return SourceResult(
                    name=source_name,
                    status=ExecutionStatus.SKIPPED,
                    error=str(e),
                    duration_ms=duration
                )
            else:
                # Re-raise if we shouldn't skip
                raise
    
    def execute_metric(
        self,
        metric_name: str,
        evaluator: Callable[[], T]
    ) -> MetricResult:
        """Execute a metric with degradation handling."""
        import time
        start = time.perf_counter()
        
        try:
            value = evaluator()
            duration = (time.perf_counter() - start) * 1000
            self.controller.record_metric(True)
            
            return MetricResult(
                name=metric_name,
                status=ExecutionStatus.SUCCESS,
                value=value,
                duration_ms=duration
            )
        except Exception as e:
            duration = (time.perf_counter() - start) * 1000
            
            if self.controller.should_skip_metric_error(metric_name, e):
                return MetricResult(
                    name=metric_name,
                    status=ExecutionStatus.FAILED,
                    error=str(e),
                    duration_ms=duration
                )
            else:
                # Re-raise if we shouldn't skip
                raise
```

### 4.5 CLI Integration

```bash
# Run with degradation mode
quivra run config.yaml --degradation best_effort

# Strict mode (fail fast)
quivra run config.yaml --degradation strict

# Exit code reflects partial success
# 0 = all success
# 1 = partial success (some failures)
# 2 = complete failure
```

### 4.6 Output Format

```json
{
  "status": "partial",
  "summary": {
    "views_total": 5,
    "views_success": 3,
    "views_partial": 1,
    "views_failed": 0,
    "views_skipped": 1
  },
  "degradation": {
    "mode": "best_effort",
    "source_failures": 1,
    "metric_failures": 2
  },
  "views": [
    {
      "name": "users",
      "status": "success"
    },
    {
      "name": "orders", 
      "status": "partial",
      "metrics_failed": ["custom_metric_1"]
    },
    {
      "name": "inventory",
      "status": "skipped",
      "error": "Source connection failed"
    }
  ]
}
```

## 5. Implementation Plan

### Phase 1: Result Types (Should)
1. Define ExecutionStatus enum
2. Implement SourceResult, MetricResult, ViewResult
3. Implement RunResult with aggregations

### Phase 2: Controller (Should)
4. Implement DegradationConfig
5. Implement DegradationController
6. Add threshold checking

### Phase 3: Executor (Should)
7. Implement ResilientExecutor
8. Integrate with source loading
9. Integrate with metric evaluation

### Phase 4: Integration (Should)
10. Add --degradation CLI flag
11. Update output formatters
12. Add partial exit codes

## 6. Testing Strategy

### Unit Tests
- Test degradation modes
- Test threshold logic
- Test partial result aggregation

### Integration Tests
- Simulate source failures
- Simulate metric failures
- Verify partial results

---

## Tasks

| ID | Task | Complexity | Priority |
|----|------|------------|----------|
| 17.17.1 | Define ExecutionStatus enum | Low | Should |
| 17.17.2 | Implement SourceResult dataclass | Low | Should |
| 17.17.3 | Implement MetricResult dataclass | Low | Should |
| 17.17.4 | Implement ViewResult dataclass | Low | Should |
| 17.17.5 | Implement RunResult with aggregations | Medium | Should |
| 17.17.6 | Implement DegradationMode enum | Low | Should |
| 17.17.7 | Implement DegradationConfig | Low | Should |
| 17.17.8 | Implement DegradationController | High | Should |
| 17.17.9 | Add threshold checking logic | Medium | Should |
| 17.17.10 | Implement ResilientExecutor | High | Should |
| 17.17.11 | Integrate degradation with source loading | Medium | Should |
| 17.17.12 | Integrate degradation with metric evaluation | Medium | Should |
| 17.17.13 | Add --degradation CLI flag | Low | Should |
| 17.17.14 | Update output formatters for partial results | Medium | Should |
| 17.17.15 | Implement partial success exit codes | Low | Should |
| 17.17.16 | Write unit tests for degradation | Medium | Should |
| 17.17.17 | Write integration tests for partial failures | Medium | Should |
| 17.17.18 | Document degradation modes | Low | Should |
