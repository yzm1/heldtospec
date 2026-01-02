# Planning Document: Parameter Injection in Evaluator

**Task ID:** 3.2.4  
**Complexity:** Medium  
**Priority:** Should  
**Owner:** A1  
**Dependencies:** 3.2.3 (completed)

## Objective

Implement parameter injection in the evaluator so that parameterized metrics can receive their runtime parameters from the config. This completes the parameterized metrics feature chain: schema definition (3.2.2) → config model (3.2.3) → runtime execution (3.2.4).

## Current State Analysis

### Evaluator Flow (src/quivra/evaluator.py)

**Current Metric Invocation:**
```python
# Line 19: _metrics_for_col returns list[str] of metric names
def _metrics_for_col(col_name: str, rules: list[ColumnMetricRule], default_metrics: list[str]) -> list[str]:
    ...
    return rule.metrics  # Returns list[str]

# Line 145: _evaluate_slice_aggregate
for m_name in task_config.default_metrics:  # Iterates strings
    metric_fn = get_metric_funcs([m_name])[0]
    raw_value = _apply_metric_and_get_value(m_name, metric_fn, slice_lf, task_config.name)

# Line 172: _evaluate_iterative_column_metrics
metric_names_for_col = _metrics_for_col(...)  # Returns list[str]
for m_name in metric_names_for_col:
    metric_fn = get_metric_funcs([m_name])[0]
    raw_value = _apply_metric_and_get_value(m_name, metric_fn, col_specific_lf, ...)

# Line 88: _apply_metric_and_get_value
result = metric_fn(data_input)  # No parameters passed!
```

### Problem

1. `task_config.default_metrics` is now `list[MetricSpec]` (can be str or ParameterizedMetric)
2. `rule.metrics` is now `list[MetricSpec]`
3. Evaluator treats them as `list[str]`
4. No parameter extraction or injection happens

### Required Changes

1. Update `_metrics_for_col()` signature and logic to handle `MetricSpec`
2. Parse metrics to extract (name, parameters) tuples
3. Pass parameters when calling `metric_fn()`
4. Handle both simple metrics (no params) and parameterized metrics

## Design

### Option 1: Parse Early, Pass Parameters as **kwargs (RECOMMENDED)

**Approach:**
- Parse `MetricSpec` early to extract (name, parameters)
- Store as tuples: `list[tuple[str, dict[str, Any]]]`
- Pass parameters using `**kwargs` when calling metrics

**Advantages:**
- Clean separation: parsing logic separate from execution
- Explicit parameter passing: `metric_fn(data, **params)`
- Type-safe: parameters validated at config load time (already done in 3.2.3)
- Flexible: metrics can have any parameter signature

**Implementation:**
```python
from .config_utils import parse_metric_spec

def _metrics_for_col(
    col_name: str,
    rules: list[ColumnMetricRule],
    default_metrics: list[MetricSpec]
) -> list[tuple[str, dict[str, Any]]]:
    """Returns list of (metric_name, parameters) tuples."""
    for rule in rules:
        for pattern_str in rule.cols:
            if is_match:
                # Parse MetricSpecs into (name, params) tuples
                return [parse_metric_spec(spec) for spec in rule.metrics]
    # Return default metrics as tuples
    return [parse_metric_spec(spec) for spec in default_metrics]

def _apply_metric_and_get_value(
    metric_name: str,
    metric_fn: Callable,
    data_input: pl.LazyFrame,
    parameters: dict[str, Any],  # NEW
    ...
) -> Any:
    try:
        if is_predictor_target_metric:
            result = metric_fn(data_input[0], data_input[1], **parameters)
        else:
            result = metric_fn(data_input, **parameters)
        return result
    except TypeError as e:
        # Handle case where metric doesn't accept parameters
        if "unexpected keyword argument" in str(e):
            # Retry without parameters (backward compatibility)
            result = metric_fn(data_input)
            return result
        raise
```

### Option 2: Use functools.partial (NOT RECOMMENDED)

**Approach:**
- Create partial functions with bound parameters
- Call partials like regular metrics

**Disadvantages:**
- Obscures parameter flow
- Harder to debug
- Less explicit

### Option 3: Custom Wrapper Class (OVER-ENGINEERED)

Too complex for current needs.

## Implementation Plan

### Step 1: Update Type Imports

**File:** `src/quivra/evaluator.py`

```python
from .config import AnalysisTask, ColumnMetricRule, MetricSpec, ThresholdRule
from .config_utils import parse_metric_spec
```

**Estimated LOC:** 2 lines

### Step 2: Update _metrics_for_col() Signature and Logic

**File:** `src/quivra/evaluator.py`

```python
def _metrics_for_col(
    col_name: str,
    rules: list[ColumnMetricRule],
    default_metrics: list[MetricSpec]  # Changed from list[str]
) -> list[tuple[str, dict[str, Any]]]:  # Changed return type
    """
    Determines the list of (metric_name, parameters) tuples to apply to a column.
    Parses MetricSpec objects (str or ParameterizedMetric) into tuples.
    """
    for rule in rules:
        for pattern_str in rule.cols:
            # ... existing match logic ...
            if is_match:
                logger.debug(
                    f"Column '{col_name}' matched rule with pattern '{pattern_str}'. "
                    f"Applying {len(rule.metrics)} metric(s)."
                )
                # Parse MetricSpecs into (name, params) tuples
                return [parse_metric_spec(spec) for spec in rule.metrics]
    
    logger.debug(
        f"Column '{col_name}' did not match any specific rule. "
        f"Applying {len(default_metrics)} default metric(s)."
    )
    # Parse default metrics
    return [parse_metric_spec(spec) for spec in default_metrics]
```

**Estimated LOC:** ~10 lines modified

### Step 3: Update _apply_metric_and_get_value() for Parameter Injection

**File:** `src/quivra/evaluator.py`

```python
def _apply_metric_and_get_value(
    metric_name: str,
    metric_fn: Callable,
    data_input: pl.LazyFrame | tuple[pl.LazyFrame, pl.Series],
    parameters: dict[str, Any],  # NEW parameter
    task_name: str,
    column_name: str | None = None,
    is_predictor_target_metric: bool = False,
) -> Any:
    """
    Applies a single metric function with parameters.
    Parameters are passed as **kwargs to the metric function.
    """
    log_context_parts = [f"AnalysisTask '{task_name}'", f"Metric '{metric_name}'"]
    if column_name:
        log_context_parts.insert(1, f"Column '{column_name}'")
    log_context = ", ".join(log_context_parts)

    # Log parameters if any
    if parameters:
        logger.debug(f"{log_context}: Executing with parameters: {parameters}")
    else:
        logger.debug(f"{log_context}: Executing.")

    try:
        if is_predictor_target_metric and isinstance(data_input, tuple):
            result = metric_fn(data_input[0], data_input[1], **parameters)
        elif isinstance(data_input, pl.LazyFrame):
            result = metric_fn(data_input, **parameters)
        else:
            logger.error(
                f"{log_context}: Invalid data_input type '{type(data_input)}'."
            )
            return "ERROR: Internal evaluator error - invalid data provided to metric"

        logger.debug(f"{log_context}: Succeeded.")
        return result
    except TypeError as e:
        # Check if error is due to unexpected kwargs (backward compatibility)
        if "unexpected keyword argument" in str(e) and parameters:
            logger.warning(
                f"{log_context}: Metric doesn't accept parameters. "
                f"Retrying without parameters for backward compatibility."
            )
            # Retry without parameters
            try:
                if is_predictor_target_metric and isinstance(data_input, tuple):
                    result = metric_fn(data_input[0], data_input[1])
                else:
                    result = metric_fn(data_input)
                return result
            except Exception as retry_e:
                logger.error(f"{log_context}: Failed even without parameters: {retry_e}")
                return f"ERROR: {retry_e}"
        # Re-raise if not a parameter issue
        raise
    except MetricError as me:
        err_msg = me.args[0] if me.args else "Metric execution failed."
        return f"ERROR: {err_msg}"
    except Exception as e:
        logger.error(
            f"{log_context}: Unexpected error: {e}",
            exc_info=True,
        )
        return f"ERROR: {type(e).__name__}: {e}"
```

**Estimated LOC:** ~50 lines modified

### Step 4: Update _evaluate_slice_aggregate()

**File:** `src/quivra/evaluator.py`

```python
def _evaluate_slice_aggregate(
    slice_lf: pl.LazyFrame, task_config: AnalysisTask, meta_info: dict[str, Any]
) -> list[dict[str, Any]]:
    """Evaluates metrics for the 'slice_aggregate' strategy."""
    results: list[dict[str, Any]] = []
    if not task_config.default_metrics:
        logger.warning(
            f"AnalysisTask '{task_config.name}' (slice_aggregate): No default_metrics defined."
        )
        return results

    # Parse metrics into (name, params) tuples
    metrics_with_params = [parse_metric_spec(spec) for spec in task_config.default_metrics]
    
    for m_name, params in metrics_with_params:  # Changed from `for m_name in ...`
        metric_fn = get_metric_funcs([m_name])[0]
        raw_value = _apply_metric_and_get_value(
            m_name, metric_fn, slice_lf, params, task_config.name  # Added params
        )
        serialized_value = _serialize_metric_value(m_name, task_config.name, raw_value)
        results.append({
            **meta_info,
            "column": meta_info.get("column_range_applied", "N/A_SLICE_AGGREGATE"),
            "metric": m_name,
            "value": serialized_value,
        })
    return results
```

**Estimated LOC:** ~15 lines modified

### Step 5: Update _evaluate_iterative_column_metrics()

**File:** `src/quivra/evaluator.py`

```python
def _evaluate_iterative_column_metrics(
    slice_lf: pl.LazyFrame, task_config: AnalysisTask, meta_info: dict[str, Any]
) -> list[dict[str, Any]]:
    """Evaluates metrics for column-iterative strategies."""
    results: list[dict[str, Any]] = []
    current_cols = slice_lf.collect_schema().names()
    if not current_cols:
        logger.warning(
            f"AnalysisTask '{task_config.name}', meta: {meta_info}: No columns."
        )
        return results

    for col_name in current_cols:
        # Now returns list[tuple[str, dict]]
        metrics_with_params = _metrics_for_col(
            col_name, task_config.column_metrics, task_config.default_metrics
        )
        if not metrics_with_params:
            logger.debug(f"Column '{col_name}': No metrics to apply.")
            continue

        for m_name, params in metrics_with_params:  # Changed from `for m_name in ...`
            metric_fn = get_metric_funcs([m_name])[0]
            col_specific_lf = slice_lf.select(col_name)
            raw_value = _apply_metric_and_get_value(
                m_name, metric_fn, col_specific_lf, params, task_config.name, col_name  # Added params
            )
            serialized_value = _serialize_metric_value(m_name, task_config.name, raw_value)
            results.append({
                **meta_info,
                "column": col_name,
                "metric": m_name,
                "value": serialized_value,
            })
    return results
```

**Estimated LOC:** ~20 lines modified

### Step 6: Update _evaluate_predictor_target()

**File:** `src/quivra/evaluator.py`

```python
def _evaluate_predictor_target(
    data_slice_tuple: tuple[pl.LazyFrame, pl.Series],
    task_config: AnalysisTask,
    meta_info: dict[str, Any],
) -> list[dict[str, Any]]:
    """Evaluates metrics for predictor_target_correlation strategy."""
    results: list[dict[str, Any]] = []
    if not task_config.default_metrics:
        logger.warning(
            f"AnalysisTask '{task_config.name}' (predictor_target_correlation): No default_metrics."
        )
        return results

    # Parse metrics into (name, params) tuples
    metrics_with_params = [parse_metric_spec(spec) for spec in task_config.default_metrics]
    
    for m_name, params in metrics_with_params:  # Changed
        metric_fn = get_metric_funcs([m_name])[0]
        raw_value = _apply_metric_and_get_value(
            m_name, metric_fn, data_slice_tuple, params,  # Added params
            task_config.name, is_predictor_target_metric=True
        )
        serialized_value = _serialize_metric_value(m_name, task_config.name, raw_value)
        results.append({
            **meta_info,
            "column": meta_info.get("target_column"),
            "metric": m_name,
            "value": serialized_value,
        })
    return results
```

**Estimated LOC:** ~15 lines modified

### Step 7: Create Example Parameterized Metric for Testing

**File:** `src/metrics/validity_checks.py`

```python
from quivra import register

@register(
    description="Check percentage of values matching regex pattern",
    param_schema={
        "pattern": {
            "type": str,
            "required": True,
            "description": "Regex pattern to match against values"
        },
        "case_sensitive": {
            "type": bool,
            "required": False,
            "default": True,
            "description": "Whether matching is case-sensitive"
        }
    }
)
def regex_match(df_slice: pl.LazyFrame, pattern: str, case_sensitive: bool = True) -> float:
    """Calculate percentage of non-null values matching regex pattern.
    
    Args:
        df_slice: LazyFrame containing single column to check
        pattern: Regex pattern to match
        case_sensitive: Whether to perform case-sensitive matching
    
    Returns:
        Percentage of non-null values matching pattern (0-100)
    """
    import re
    
    col_name = df_slice.collect_schema().names()[0]
    
    # Compile pattern
    flags = 0 if case_sensitive else re.IGNORECASE
    try:
        compiled_pattern = re.compile(pattern, flags)
    except re.error as e:
        raise ValueError(f"Invalid regex pattern '{pattern}': {e}")
    
    # Collect data
    data = df_slice.select(col_name).collect()
    values = data[col_name].to_list()
    
    # Filter out nulls
    non_null_values = [v for v in values if v is not None]
    if not non_null_values:
        return 0.0
    
    # Count matches
    matches = sum(1 for v in non_null_values if compiled_pattern.search(str(v)))
    
    percentage = (matches / len(non_null_values)) * 100
    return round(percentage, 2)
```

**Estimated LOC:** ~40 lines

### Step 8: Comprehensive Testing

**File:** `tests/unit/test_parameterized_metric_execution.py`

```python
import pytest
import polars as pl

from quivra.config import AnalysisTask
from quivra.evaluator import _evaluate_iterative_column_metrics, _metrics_for_col
from quivra.registry import register


@pytest.fixture(autouse=True)
def clear_registry():
    from quivra import registry
    registry._REGISTRY.clear()
    yield
    registry._REGISTRY.clear()


def test_metrics_for_col_with_simple_strings():
    """Test _metrics_for_col with simple string metrics (backward compatible)."""
    task = AnalysisTask(
        name="test",
        data_source_name="ds",
        data_view_strategy="column_global",
        default_metrics=["row_count", "column_mean"]
    )
    
    result = _metrics_for_col("col1", [], task.default_metrics)
    
    assert len(result) == 2
    assert result[0] == ("row_count", {})
    assert result[1] == ("column_mean", {})


def test_metrics_for_col_with_parameters():
    """Test _metrics_for_col with parameterized metrics."""
    task = AnalysisTask(
        name="test",
        data_source_name="ds",
        data_view_strategy="column_global",
        default_metrics=[
            "row_count",
            {"name": "regex_match", "parameters": {"pattern": "^[A-Z]+$"}}
        ]
    )
    
    result = _metrics_for_col("col1", [], task.default_metrics)
    
    assert len(result) == 2
    assert result[0] == ("row_count", {})
    assert result[1] == ("regex_match", {"pattern": "^[A-Z]+$"})


def test_evaluate_with_parameterized_metric():
    """Test full evaluation with parameterized metric."""
    # Register a test metric
    @register(
        param_schema={
            "threshold": {"type": int, "required": True, "description": "Threshold"}
        }
    )
    def threshold_check(df: pl.LazyFrame, threshold: int) -> bool:
        return df.select(pl.count()).collect()[0, 0] > threshold
    
    # Create task with parameterized metric
    task = AnalysisTask(
        name="test_task",
        data_source_name="ds",
        data_view_strategy="column_global",
        default_metrics=[
            {"name": "threshold_check", "parameters": {"threshold": 5}}
        ]
    )
    
    # Create test data
    df = pl.LazyFrame({"col1": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]})
    
    # Evaluate
    results = _evaluate_iterative_column_metrics(df, task, {})
    
    assert len(results) == 1
    assert results[0]["metric"] == "threshold_check"
    assert results[0]["column"] == "col1"
    assert results[0]["value"] is True  # 10 rows > threshold 5


def test_backward_compatibility_no_parameters():
    """Test that metrics without param_schema still work."""
    @register
    def simple_metric(df: pl.LazyFrame) -> int:
        return df.select(pl.count()).collect()[0, 0]
    
    task = AnalysisTask(
        name="test",
        data_source_name="ds",
        data_view_strategy="column_global",
        default_metrics=["simple_metric"]
    )
    
    df = pl.LazyFrame({"col1": [1, 2, 3]})
    results = _evaluate_iterative_column_metrics(df, task, {})
    
    assert len(results) == 1
    assert results[0]["value"] == 3


def test_mixed_simple_and_parameterized_metrics():
    """Test evaluation with mix of simple and parameterized metrics."""
    @register
    def count_metric(df: pl.LazyFrame) -> int:
        return df.select(pl.count()).collect()[0, 0]
    
    @register(
        param_schema={
            "multiplier": {"type": int, "required": True, "description": "Multiplier"}
        }
    )
    def multiply_count(df: pl.LazyFrame, multiplier: int) -> int:
        count = df.select(pl.count()).collect()[0, 0]
        return count * multiplier
    
    task = AnalysisTask(
        name="test",
        data_source_name="ds",
        data_view_strategy="column_global",
        default_metrics=[
            "count_metric",
            {"name": "multiply_count", "parameters": {"multiplier": 10}}
        ]
    )
    
    df = pl.LazyFrame({"col1": [1, 2, 3]})
    results = _evaluate_iterative_column_metrics(df, task, {})
    
    assert len(results) == 2
    assert results[0]["metric"] == "count_metric"
    assert results[0]["value"] == 3
    assert results[1]["metric"] == "multiply_count"
    assert results[1]["value"] == 30
```

**Estimated Tests:** 6-8 tests

## Risk Assessment

### Low Risk
- **Type Safety:** Parameters validated at config load time (task 3.2.3)
- **Backward Compatibility:** Simple metrics work unchanged
- **Error Handling:** TypeError catch for unexpected kwargs

### Medium Risk
- **Metric Signature Mismatch:** Metric expects different parameters than provided
  - **Mitigation:** Validation in task 3.2.3 catches this
- **Performance:** Extra parsing overhead
  - **Mitigation:** Minimal - one parse per metric per execution

## Acceptance Criteria

1. ✅ `_metrics_for_col()` returns `list[tuple[str, dict]]`
2. ✅ `_apply_metric_and_get_value()` accepts and passes parameters
3. ✅ All evaluation handlers use parameter injection
4. ✅ Backward compatible: simple metrics work unchanged
5. ✅ Example parameterized metric (`regex_match`) implemented
6. ✅ 6-8 comprehensive tests pass
7. ✅ All existing tests still pass
8. ✅ Integration test with real config file

## Success Metrics

- All existing tests pass (backward compatibility)
- 6-8 new tests added and passing
- Can run parameterized metric from YAML config
- Clear logging of parameter usage

## References

- **Task 3.2.2:** param_schema in decorator (foundation)
- **Task 3.2.3:** Config model for parameters (completed)
- **Tasks 3.3.5-3.3.9:** Parameterized metric implementations (next)
