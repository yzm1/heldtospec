# Design: Signal Handling (Graceful Shutdown)

**Status**: Draft  
**Priority**: Must  
**Complexity**: Medium  
**Author**: Quivra Team  
**Created**: 2026-01-05  

---

## 1. Problem Statement

Quivra currently has no signal handling for SIGINT (Ctrl+C) or SIGTERM. When users interrupt a long-running validation:

1. **No cleanup occurs** - Temporary files, partial outputs, or open connections may be left behind
2. **No graceful exit** - The process terminates abruptly with a Python traceback
3. **No partial results** - All progress is lost; users get nothing
4. **Poor CI/CD integration** - Build systems can't cleanly terminate Quivra jobs
5. **Confusing UX** - Users see ugly `KeyboardInterrupt` stack traces

## 2. Goals

- **G1**: Catch SIGINT/SIGTERM and exit gracefully without stack traces
- **G2**: Clean up temporary resources (files, connections) on interrupt
- **G3**: Optionally save partial results when interrupted mid-validation
- **G4**: Provide clear user feedback during shutdown
- **G5**: Support configurable shutdown timeout before force-kill

## 3. Non-Goals

- **NG1**: Windows-specific signal handling (SIGBREAK, etc.) - out of scope for v1
- **NG2**: Signal-based IPC between Quivra processes
- **NG3**: Custom signal handlers beyond SIGINT/SIGTERM

## 4. Technical Design

### 4.1 Architecture Overview

```
┌─────────────────────────────────────────────────────────────┐
│                      CLI Entry Point                         │
│  ┌─────────────────────────────────────────────────────────┐ │
│  │                  SignalManager                          │ │
│  │  - register_handlers()                                  │ │
│  │  - shutdown_requested: bool                             │ │
│  │  - cleanup_callbacks: List[Callable]                    │ │
│  └─────────────────────────────────────────────────────────┘ │
│                            ↓                                 │
│  ┌─────────────────────────────────────────────────────────┐ │
│  │              Validation Engine                          │ │
│  │  - checks shutdown_requested between metrics            │ │
│  │  - calls cleanup_callbacks on exit                      │ │
│  └─────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────┘
```

### 4.2 Core Components

#### 4.2.1 SignalManager Class

```python
# src/quivra/signals.py

import signal
import sys
import threading
from typing import Callable, List
from contextlib import contextmanager

class SignalManager:
    """Manages graceful shutdown on SIGINT/SIGTERM."""
    
    _instance: "SignalManager | None" = None
    
    def __init__(self) -> None:
        self._shutdown_requested = threading.Event()
        self._cleanup_callbacks: List[Callable[[], None]] = []
        self._original_handlers: dict = {}
        self._shutdown_timeout: float = 5.0
    
    @classmethod
    def get_instance(cls) -> "SignalManager":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance
    
    @property
    def shutdown_requested(self) -> bool:
        return self._shutdown_requested.is_set()
    
    def request_shutdown(self) -> None:
        self._shutdown_requested.set()
    
    def register_cleanup(self, callback: Callable[[], None]) -> None:
        self._cleanup_callbacks.append(callback)
    
    def unregister_cleanup(self, callback: Callable[[], None]) -> None:
        if callback in self._cleanup_callbacks:
            self._cleanup_callbacks.remove(callback)
    
    def _handle_signal(self, signum: int, frame) -> None:
        sig_name = signal.Signals(signum).name
        print(f"\n⚠️  Received {sig_name}, shutting down gracefully...")
        self.request_shutdown()
        self._run_cleanup()
        sys.exit(128 + signum)  # Standard Unix exit code
    
    def _run_cleanup(self) -> None:
        for callback in reversed(self._cleanup_callbacks):
            try:
                callback()
            except Exception as e:
                print(f"Cleanup error: {e}")
    
    def install_handlers(self) -> None:
        for sig in (signal.SIGINT, signal.SIGTERM):
            self._original_handlers[sig] = signal.signal(sig, self._handle_signal)
    
    def restore_handlers(self) -> None:
        for sig, handler in self._original_handlers.items():
            signal.signal(sig, handler)
        self._original_handlers.clear()

@contextmanager
def graceful_shutdown():
    """Context manager for graceful shutdown handling."""
    manager = SignalManager.get_instance()
    manager.install_handlers()
    try:
        yield manager
    finally:
        manager.restore_handlers()
```

#### 4.2.2 CLI Integration

```python
# src/quivra/cli/main.py

from quivra.signals import graceful_shutdown

@app.command()
def run(config_path: Path, ...):
    with graceful_shutdown() as signals:
        # Register cleanup for any resources
        signals.register_cleanup(lambda: cleanup_temp_files())
        
        # Run validation with periodic shutdown checks
        result = run_validation(config, signal_manager=signals)
```

#### 4.2.3 Validation Engine Integration

```python
# src/quivra/evaluator.py

def evaluate_metrics(df, metrics, signal_manager=None):
    results = []
    for metric in metrics:
        # Check for shutdown between metrics
        if signal_manager and signal_manager.shutdown_requested:
            print("⚠️  Validation interrupted. Partial results available.")
            break
        
        result = metric.evaluate(df)
        results.append(result)
    
    return results
```

### 4.3 Exit Codes

| Exit Code | Meaning |
|-----------|---------|
| 0 | Success |
| 1 | Validation failed (thresholds not met) |
| 2 | Configuration error |
| 128 + 2 = 130 | Interrupted by SIGINT (Ctrl+C) |
| 128 + 15 = 143 | Terminated by SIGTERM |

### 4.4 Partial Results

When interrupted, Quivra will:

1. Complete the current metric evaluation (no mid-metric abort)
2. Mark remaining metrics as `status: "interrupted"`
3. Save partial results to output file (if configured)
4. Exit with code 130 (SIGINT) or 143 (SIGTERM)

```yaml
# Partial result example
validation_id: "abc123"
status: "interrupted"
completed_metrics: 5
total_metrics: 12
results:
  - metric: row_count
    status: passed
  - metric: null_check
    status: failed
  - metric: regex_match
    status: interrupted  # Not evaluated
```

### 4.5 Configuration Options

```yaml
# quivra.yaml
runtime:
  graceful_shutdown:
    enabled: true  # default: true
    timeout_seconds: 5  # max wait for cleanup
    save_partial_results: true  # save progress on interrupt
```

## 5. Implementation Plan

### Phase 1: Core Signal Handling (Must)
1. Create `src/quivra/signals.py` with `SignalManager`
2. Integrate with CLI entry points
3. Add exit code documentation

### Phase 2: Cleanup Callbacks (Must)
4. Add cleanup registration mechanism
5. Integrate with temp file handling
6. Integrate with database connections (if open)

### Phase 3: Partial Results (Should)
7. Add shutdown check in evaluator loop
8. Implement partial result serialization
9. Add `status: interrupted` to result schema

### Phase 4: Configuration (Should)
10. Add `runtime.graceful_shutdown` config options
11. Document configuration in CONFIG_REFERENCE.md

## 6. Testing Strategy

### Unit Tests
- Test signal handler installation/uninstallation
- Test cleanup callback registration/execution
- Test shutdown flag propagation

### Integration Tests
- Test Ctrl+C during long validation (mock signals)
- Test partial results are saved correctly
- Test cleanup is executed on interrupt

### Manual Testing
- Run `quivra run config.yaml` and press Ctrl+C
- Verify clean exit without traceback
- Verify partial results saved

## 7. Risks & Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| Signal handling differs on Windows | Medium | Document Linux/macOS focus; add Windows compatibility in v1.1 |
| Cleanup callbacks throw exceptions | Low | Catch exceptions in cleanup loop, log and continue |
| Deadlock if signal during I/O | Low | Use threading.Event for atomic shutdown flag |

## 8. Open Questions

1. Should we support `--no-cleanup` flag for debugging?
2. Should partial results go to a different file (e.g., `.partial.json`)?
3. Should we emit a structured log event for monitoring systems?

## 9. References

- [Python signal module](https://docs.python.org/3/library/signal.html)
- [Standard Unix exit codes](https://tldp.org/LDP/abs/html/exitcodes.html)
- [Graceful shutdown patterns](https://cloud.google.com/blog/products/containers-kubernetes/kubernetes-best-practices-termination-grace-period)

---

## Tasks

| ID | Task | Complexity | Priority |
|----|------|------------|----------|
| 17.1.1 | Create `src/quivra/signals.py` with SignalManager class | Medium | Must |
| 17.1.2 | Implement singleton pattern for global signal state | Low | Must |
| 17.1.3 | Add SIGINT/SIGTERM handlers with graceful messages | Low | Must |
| 17.1.4 | Implement cleanup callback registration mechanism | Low | Must |
| 17.1.5 | Integrate signal handling with CLI entry points | Medium | Must |
| 17.1.6 | Add shutdown check loop in evaluator | Low | Should |
| 17.1.7 | Implement partial result serialization | Medium | Should |
| 17.1.8 | Add `status: interrupted` to result schema | Low | Should |
| 17.1.9 | Add `runtime.graceful_shutdown` config options | Low | Should |
| 17.1.10 | Write unit tests for SignalManager | Medium | Must |
| 17.1.11 | Write integration tests for graceful shutdown | Medium | Should |
| 17.1.12 | Document signal handling behavior in CLI docs | Low | Should |
