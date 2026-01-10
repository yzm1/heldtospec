# Planning Document: Standardize Logging Across All Modules (Task 19.7.2)

**Task ID**: 19.7.2  
**Description**: Standardize logging across all modules  
**Complexity**: Medium  
**Priority**: Should  
**Owner**: A3  

---

## Overview

Currently, Quivra's logging is inconsistent across modules. Some use `from quivra.log import logger`, others use `logging.getLogger(__name__)`, and some have no logging at all. This task will:
1. Establish a consistent logging pattern across all modules
2. Provide helper functions for common logging patterns
3. Ensure proper logger hierarchy (quivra.*)
4. Add missing logging to key operations

---

## Current State Analysis

### Logging Patterns Found

**Pattern 1: Using quivra.log logger**
```python
from quivra.log import logger
```
Files: `cli/watch.py`, `cli/contract.py`

**Pattern 2: Module-specific logger**
```python
import logging
logger = logging.getLogger(__name__)
```
Files: `validator.py`, `schema_cache.py`, `sampling/sampler.py`, `config/versioning.py`, `evaluator.py`

**Pattern 3: No logger (uses print or no logging)**
Many modules lack structured logging.

### Issues with Current Approach

1. **Inconsistent logger names**: Mix of `"quivra"` and `"quivra.module.submodule"`
2. **Missing logger hierarchy**: Module loggers don't inherit from root `quivra` logger properly
3. **No debug logging**: Many operations happen silently
4. **Duplicated setup**: Multiple files configure logging independently
5. **Testing issues**: Logger setup conflicts with pytest caplog

---

## Design Decisions

### Decision 1: Logger Hierarchy

**Chosen Approach**: Use Python's standard logger hierarchy
```python
import logging
logger = logging.getLogger(__name__)
```

**Rationale**:
- Standard Python practice
- Automatic hierarchy (e.g., `quivra.evaluator` inherits from `quivra`)
- Easy filtering by module in logs
- pytest-friendly (caplog works automatically)
- No circular imports

**Migration**:
- Replace `from quivra.log import logger` with module-specific loggers
- Keep `quivra.log` for configuration only

### Decision 2: Configuration Centralization

**Approach**: Keep `quivra/log.py` as the single configuration point
- Sets up root `quivra` logger
- Configures format, handlers, level
- Provides `set_log_level()` for dynamic changes
- All module loggers inherit configuration automatically

**Benefits**:
- Single source of truth
- No duplicated setup code
- Easy to customize (environment variables, CLI args)

### Decision 3: Helper Functions

Add to `quivra/log.py`:
```python
def get_logger(name: str | None = None) -> logging.Logger:
    """Get a Quivra logger for the given module.
    
    Args:
        name: Module name (use __name__). If None, returns root quivra logger.
    
    Returns:
        Configured logger instance.
    
    Example:
        >>> from quivra.log import get_logger
        >>> logger = get_logger(__name__)
        >>> logger.info("Processing started")
    """
    if name is None:
        return logging.getLogger(LOGGER_NAME)
    
    # Ensure name starts with "quivra."
    if not name.startswith("quivra."):
        if name == "quivra":
            return logging.getLogger(LOGGER_NAME)
        name = f"{LOGGER_NAME}.{name}"
    
    return logging.getLogger(name)


def log_execution(logger: logging.Logger, operation: str):
    """Context manager for logging operation start/end with timing.
    
    Example:
        >>> with log_execution(logger, "data ingestion"):
        >>>     load_data()
        INFO: Starting data ingestion
        INFO: Completed data ingestion in 2.34s
    """
    import time
    logger.info(f"Starting {operation}")
    start = time.perf_counter()
    try:
        yield
    finally:
        elapsed = time.perf_counter() - start
        logger.info(f"Completed {operation} in {elapsed:.2f}s")
```

### Decision 4: Logging Levels

**Guidelines**:
- `DEBUG`: Detailed diagnostic info (data samples, intermediate values)
- `INFO`: High-level operations (loading data, running metrics, validation results)
- `WARNING`: Recoverable issues (missing optional config, using defaults)
- `ERROR`: Failures that prevent completion
- `CRITICAL`: System-level failures (should rarely be used)

**Examples**:
```python
logger.debug(f"Processing {len(df)} rows from {source_name}")
logger.info("Loaded data from sales.csv (1000 rows, 10 columns)")
logger.warning("No thresholds defined for metric 'completeness', skipping validation")
logger.error(f"Failed to load data from {path}: {error}")
```

### Decision 5: Structured Logging (Future)

For now, keep simple string logging. Task 19.7.3 will add structured logging with:
- Correlation IDs
- JSON output format
- Context managers for nested operations
- Integration with observability tools

---

## Implementation Plan

### Phase 1: Update log.py with helper functions
1. Add `get_logger()` function
2. Add `log_execution()` context manager
3. Update docstrings and examples

### Phase 2: Standardize existing loggers
Update files to use module-specific loggers:
- `src/quivra/validator.py` (already uses `__name__`, verify)
- `src/quivra/schema_cache.py` (already uses `__name__`, verify)
- `src/quivra/sampling/sampler.py` (already uses `__name__`, verify)
- `src/quivra/config/versioning.py` (already uses `__name__`, verify)
- `src/quivra/evaluator.py` (needs logger, currently uses print?)
- `src/quivra/cli/watch.py` (change from `from quivra.log import logger`)
- `src/quivra/cli/contract.py` (change from `from quivra.log import logger`)

### Phase 3: Add missing logging
Add loggers to modules that lack structured logging:
- `src/quivra/loader.py` - Data ingestion operations
- `src/quivra/registry.py` - Metric registration
- `src/quivra/runner.py` - Task execution
- `src/quivra/config/loader.py` - Config loading

### Phase 4: Add informative log messages
Add key INFO-level messages for:
- Data source loading (source name, rows, columns)
- Metric execution (metric name, scope, execution time)
- Validation results (passed/failed tasks)
- Output generation (format, destination)

### Phase 5: Testing
- Verify all loggers inherit from `quivra` root
- Test log level changes propagate correctly
- Ensure pytest caplog captures logs properly
- Check for duplicate log messages

---

## Files to Modify

### High Priority (CLI and core execution)
1. `src/quivra/log.py` - Add helper functions
2. `src/quivra/cli/watch.py` - Use module logger
3. `src/quivra/cli/contract.py` - Use module logger
4. `src/quivra/evaluator.py` - Add comprehensive logging
5. `src/quivra/loader.py` - Add data loading logs
6. `src/quivra/runner.py` - Add task execution logs

### Medium Priority (already have loggers, verify consistency)
7. `src/quivra/validator.py` - Verify pattern
8. `src/quivra/schema_cache.py` - Verify pattern
9. `src/quivra/sampling/sampler.py` - Verify pattern
10. `src/quivra/config/versioning.py` - Verify pattern

### Low Priority (add if time permits)
11. `src/quivra/registry.py` - Metric registration logging
12. `src/quivra/config/loader.py` - Config loading logging
13. `src/quivra/output/plugins.py` - Output generation logging

---

## Example Transformations

### Before (cli/watch.py)
```python
from quivra.log import logger

def watch_command():
    logger.info("Starting watch mode")
```

### After (cli/watch.py)
```python
import logging
logger = logging.getLogger(__name__)

def watch_command():
    logger.info("Starting watch mode")
```

### Before (evaluator.py - no logging)
```python
def evaluate_task(task, df):
    # No logging
    result = run_metrics(task, df)
    return result
```

### After (evaluator.py - with logging)
```python
import logging
logger = logging.getLogger(__name__)

def evaluate_task(task, df):
    logger.info(f"Evaluating task: {task.name}")
    logger.debug(f"Input data: {len(df)} rows")
    
    try:
        result = run_metrics(task, df)
        logger.info(f"Task '{task.name}' completed successfully")
        return result
    except Exception as e:
        logger.error(f"Task '{task.name}' failed: {e}")
        raise
```

---

## Testing Strategy

### Unit Tests
Create `tests/unit/test_logging.py`:
```python
def test_get_logger_returns_quivra_child():
    """Test that get_logger creates proper hierarchy."""
    from quivra.log import get_logger
    logger = get_logger("test_module")
    assert logger.name.startswith("quivra.")

def test_module_logger_inherits_level():
    """Test that module loggers inherit root level."""
    from quivra.log import set_log_level
    import logging
    
    set_log_level("DEBUG")
    logger = logging.getLogger("quivra.test")
    assert logger.level <= logging.DEBUG

def test_log_execution_context(caplog):
    """Test log_execution context manager."""
    from quivra.log import log_execution, get_logger
    
    logger = get_logger(__name__)
    with log_execution(logger, "test operation"):
        pass
    
    assert "Starting test operation" in caplog.text
    assert "Completed test operation" in caplog.text
```

### Integration Tests
- Run full validation pipeline with `--log-level DEBUG`
- Verify all operations are logged appropriately
- Check for duplicate messages
- Ensure no print statements remain

---

## Success Criteria

- ✓ All modules use `logging.getLogger(__name__)` pattern
- ✓ No `from quivra.log import logger` imports (except in log.py itself)
- ✓ Helper functions added to `quivra/log.py`
- ✓ Key operations have INFO-level logging
- ✓ No duplicate log messages
- ✓ pytest caplog works correctly
- ✓ Logger hierarchy follows `quivra.*` pattern
- ✓ All tests pass

---

## Future Enhancements (Task 19.7.3)

- Add correlation IDs for request tracking
- Structured logging with JSON output
- Integration with OpenTelemetry/DataDog
- Log sampling for high-volume operations
- Context managers for nested operations

---

## References

- Python logging best practices: https://docs.python.org/3/howto/logging.html
- pytest logging: https://docs.pytest.org/en/stable/logging.html
- Task 19.7.1: Exception hierarchy (completed)
- Task 19.7.3: Structured logging (future)

---

## Estimated Effort

- Helper functions: 30 minutes
- File updates: 1-1.5 hours (10 files)
- Testing: 30 minutes
- Total: ~2-2.5 hours

---

*Planning document created by A3 on 2025-01-10*
