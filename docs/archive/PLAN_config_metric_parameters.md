# Planning Document: Config Model for Metric Parameters

**Task ID:** 3.2.3  
**Complexity:** Medium  
**Priority:** Should  
**Owner:** A1  
**Dependencies:** 3.2.2 (completed)

## Objective

Update the configuration model to support passing parameters to metrics from YAML configs, enabling users to configure parameterized metrics like `regex_match(pattern="^[A-Z]{3}$")` or `column_percentile(p=95)` directly in their analysis task definitions.

## Current State Analysis

### Existing Config Structure (src/quivra/config.py)

```python
class AnalysisTask(BaseModel):
    name: str
    data_source_name: str  # alias: "dataset"
    data_view_strategy: str  # alias: "view"
    strategy_options: dict[str, Any]
    default_metrics: list[str]  # List of metric names
    column_metrics: list[ColumnMetricRule]  # Rules for specific columns
    thresholds: dict[str, ThresholdRule]
    column_thresholds: dict[str, dict[str, ThresholdRule]]

class ColumnMetricRule(BaseModel):
    cols: list[str]  # Column patterns
    metrics: list[str]  # List of metric names
```

**Current YAML Format:**
```yaml
analysis_tasks:
  - name: basic_checks
    dataset: my_data
    view: column_global
    default_metrics:
      - row_count
      - column_mean
    column_metrics:
      - cols: ["^value.*$"]
        metrics: [column_stddev, column_max]
```

### Gap Analysis

**Problem:** Metrics are currently specified as simple strings, with no way to pass parameters.

**Need:** Support both simple metrics (`row_count`) and parameterized metrics (`regex_match` with `pattern` parameter).

## Requirements

### Functional Requirements

1. Support parameterized metrics in `default_metrics` and `column_metrics`
2. Backward compatible: simple string format `"row_count"` still works
3. New format: `{name: "regex_match", parameters: {pattern: "^[A-Z]+$"}}`
4. Validate parameter types against registered metric's `param_schema`
5. Validate required parameters are provided
6. Apply defaults for optional parameters if not specified
7. Clear error messages for invalid parameters

### Non-Functional Requirements

- **Backward Compatibility:** Existing configs with string metrics work unchanged
- **Type Safety:** Pydantic validation catches config errors at load time
- **Extensibility:** Design supports future enhancements (nested parameters, validation rules)
- **Clarity:** YAML format is intuitive and self-documenting

## Design

### Option 1: Union Type (String | Dict) - **RECOMMENDED**

**Config Model:**
```python
from typing import Union

# New type for metric specification
MetricSpec = Union[str, dict[str, Any]]

class AnalysisTask(BaseModel):
    default_metrics: list[MetricSpec]  # Can be str or dict
    column_metrics: list[ColumnMetricRule]

class ColumnMetricRule(BaseModel):
    cols: list[str]
    metrics: list[MetricSpec]  # Can be str or dict
```

**YAML Format:**
```yaml
analysis_tasks:
  - name: validation_checks
    dataset: my_data
    view: column_global
    
    # Mix simple and parameterized metrics
    default_metrics:
      - row_count  # Simple string (backward compatible)
      - column_null_percentage
      - name: regex_match  # Parameterized metric
        parameters:
          pattern: "^[A-Z]{3}$"
          case_sensitive: true
      - name: column_percentile
        parameters:
          p: 95
    
    column_metrics:
      - cols: ["email"]
        metrics:
          - name: regex_match
            parameters:
              pattern: "^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\\.[a-zA-Z]{2,}$"
      - cols: ["status"]
        metrics:
          - name: enum_check
            parameters:
              allowed_values: ["pending", "approved", "rejected"]
```

**Advantages:**
- Backward compatible (strings still work)
- Clear, explicit syntax for parameters
- Easy to parse and validate
- Pydantic handles union types well

**Disadvantages:**
- Slightly more verbose than alternatives
- Need custom validation logic for parameter types

### Option 2: String with Inline Parameters (NOT RECOMMENDED)

**YAML Format:**
```yaml
default_metrics:
  - "row_count"
  - "regex_match(pattern='^[A-Z]{3}$', case_sensitive=true)"
```

**Disadvantages:**
- Requires parsing Python-like syntax from strings
- Complex error handling
- Type validation difficult
- Less YAML-idiomatic

### Option 3: Always Use Dict Format (NOT RECOMMENDED)

**YAML Format:**
```yaml
default_metrics:
  - name: row_count
  - name: column_mean
  - name: regex_match
    parameters:
      pattern: "^[A-Z]{3}$"
```

**Disadvantages:**
- Breaks backward compatibility completely
- More verbose for simple metrics
- Requires config migration

## Implementation Plan

### Step 1: Create MetricSpec Type and Pydantic Model

**File:** `src/quivra/config.py`

```python
from typing import Any, Union
from pydantic import BaseModel, Field, model_validator

class ParameterizedMetric(BaseModel):
    """Represents a metric with parameters."""
    name: str
    parameters: dict[str, Any] = Field(default_factory=dict)

# Union type: either a simple string or a parameterized metric dict
MetricSpec = Union[str, ParameterizedMetric]
```

**Estimated LOC:** ~15 lines

### Step 2: Update AnalysisTask and ColumnMetricRule

**File:** `src/quivra/config.py`

```python
class ColumnMetricRule(BaseModel):
    cols: list[str]
    metrics: list[MetricSpec]  # Changed from list[str]

class AnalysisTask(BaseModel):
    # ... existing fields ...
    default_metrics: list[MetricSpec] = Field(default_factory=list)  # Changed
    column_metrics: list[ColumnMetricRule] = Field(default_factory=list)
```

**Estimated LOC:** ~5 lines modified

### Step 3: Add Helper Functions for Metric Parsing

**File:** `src/quivra/config.py` or new `src/quivra/config_utils.py`

```python
def parse_metric_spec(spec: MetricSpec) -> tuple[str, dict[str, Any]]:
    """Parse a MetricSpec into (metric_name, parameters).
    
    Args:
        spec: Either a string (simple metric) or ParameterizedMetric
        
    Returns:
        Tuple of (metric_name, parameters_dict)
        
    Examples:
        parse_metric_spec("row_count") -> ("row_count", {})
        parse_metric_spec({"name": "regex_match", "parameters": {...}}) 
            -> ("regex_match", {...})
    """
    if isinstance(spec, str):
        return (spec, {})
    elif isinstance(spec, ParameterizedMetric):
        return (spec.name, spec.parameters)
    elif isinstance(spec, dict):
        # Handle dict input during parsing
        return (spec["name"], spec.get("parameters", {}))
    else:
        raise ConfigError(f"Invalid metric spec: {spec}")


def get_all_metrics_from_task(task: AnalysisTask) -> list[tuple[str, dict[str, Any]]]:
    """Extract all metrics with parameters from an AnalysisTask.
    
    Returns:
        List of (metric_name, parameters) tuples
    """
    metrics = []
    
    # Parse default_metrics
    for spec in task.default_metrics:
        metrics.append(parse_metric_spec(spec))
    
    # Parse column_metrics
    for rule in task.column_metrics:
        for spec in rule.metrics:
            metrics.append(parse_metric_spec(spec))
    
    return metrics
```

**Estimated LOC:** ~40 lines

### Step 4: Add Parameter Validation Against param_schema

**File:** `src/quivra/validator.py` (or new `src/quivra/config_validators.py`)

```python
from . import registry
from .errors import ConfigError

def validate_metric_parameters(
    metric_name: str, 
    parameters: dict[str, Any]
) -> None:
    """Validate provided parameters against metric's param_schema.
    
    Args:
        metric_name: Name of the metric
        parameters: Parameters provided in config
        
    Raises:
        ConfigError: If parameters are invalid
    """
    # Get metric metadata
    try:
        metadata = registry.get_metric_metadata(metric_name)
    except ConfigError:
        raise ConfigError(f"Unknown metric: '{metric_name}'")
    
    # If metric has no param_schema, it shouldn't have parameters
    if metadata.param_schema is None:
        if parameters:
            raise ConfigError(
                f"Metric '{metric_name}' does not accept parameters, "
                f"but got: {list(parameters.keys())}"
            )
        return
    
    schema = metadata.param_schema
    
    # Check for unknown parameters
    unknown = set(parameters.keys()) - set(schema.keys())
    if unknown:
        raise ConfigError(
            f"Metric '{metric_name}' received unknown parameters: {unknown}. "
            f"Valid parameters: {list(schema.keys())}"
        )
    
    # Check required parameters are provided
    for param_name, param_def in schema.items():
        is_required = param_def.get("required", False)
        if is_required and param_name not in parameters:
            raise ConfigError(
                f"Metric '{metric_name}' missing required parameter: '{param_name}'"
            )
    
    # Validate parameter types
    for param_name, param_value in parameters.items():
        param_def = schema[param_name]
        expected_type = param_def["type"]
        
        if not isinstance(param_value, expected_type):
            raise ConfigError(
                f"Metric '{metric_name}' parameter '{param_name}' expected type "
                f"{expected_type.__name__}, got {type(param_value).__name__}"
            )


def validate_analysis_task_metrics(task: AnalysisTask) -> list[str]:
    """Validate all metrics in an AnalysisTask.
    
    Returns:
        List of validation error messages (empty if valid)
    """
    errors = []
    
    # Get all metrics from task
    all_metrics = get_all_metrics_from_task(task)
    
    for metric_name, parameters in all_metrics:
        try:
            validate_metric_parameters(metric_name, parameters)
        except ConfigError as e:
            errors.append(f"Task '{task.name}': {e}")
    
    return errors
```

**Estimated LOC:** ~80 lines

### Step 5: Update Evaluator to Use Parameters

**File:** `src/quivra/evaluator.py`

This is OUT OF SCOPE for task 3.2.3. Task 3.2.4 will handle parameter injection during metric invocation. For now, we only need to:

1. Parse parameters from config
2. Store them alongside metric names
3. Pass them through to evaluator (which will ignore them until 3.2.4)

**Minimal Change:**
```python
# In evaluator.py, when getting metrics from config
def _get_metrics_for_task(task: AnalysisTask):
    """Extract metrics with parameters from task config."""
    from .config_utils import parse_metric_spec
    
    metrics_with_params = []
    for spec in task.default_metrics:
        name, params = parse_metric_spec(spec)
        metrics_with_params.append((name, params))
    
    return metrics_with_params
```

**Note:** Full parameter injection will be in task 3.2.4.

### Step 6: Comprehensive Testing

**File:** `tests/unit/test_config_metric_parameters.py`

```python
def test_parse_simple_metric_string():
    """Test parsing simple string metric."""
    name, params = parse_metric_spec("row_count")
    assert name == "row_count"
    assert params == {}


def test_parse_parameterized_metric_dict():
    """Test parsing parameterized metric as dict."""
    spec = {"name": "regex_match", "parameters": {"pattern": "^[A-Z]+$"}}
    name, params = parse_metric_spec(spec)
    assert name == "regex_match"
    assert params == {"pattern": "^[A-Z]+$"}


def test_config_loading_with_mixed_metrics():
    """Test loading config with both simple and parameterized metrics."""
    yaml_content = """
    data_sources:
      - name: test_ds
        files:
          - alias: f1
            path: test.csv
    
    analysis_tasks:
      - name: test_task
        dataset: test_ds
        view: column_global
        default_metrics:
          - row_count
          - name: regex_match
            parameters:
              pattern: "^[A-Z]{3}$"
    """
    config = yaml.safe_load(yaml_content)
    root = RootConfig.model_validate(config)
    
    task = root.analysis_tasks[0]
    assert len(task.default_metrics) == 2
    assert task.default_metrics[0] == "row_count"
    assert isinstance(task.default_metrics[1], dict)


def test_validate_metric_parameters_required():
    """Test validation catches missing required parameters."""
    # Assuming regex_match has required 'pattern' parameter
    with pytest.raises(ConfigError, match="missing required parameter"):
        validate_metric_parameters("regex_match", {})


def test_validate_metric_parameters_unknown():
    """Test validation catches unknown parameters."""
    with pytest.raises(ConfigError, match="unknown parameters"):
        validate_metric_parameters("row_count", {"bad_param": 123})


def test_validate_metric_parameters_type_mismatch():
    """Test validation catches type mismatches."""
    with pytest.raises(ConfigError, match="expected type"):
        validate_metric_parameters(
            "regex_match", 
            {"pattern": 123}  # Should be string
        )


def test_backward_compatibility_string_metrics():
    """Test that existing configs with string metrics still work."""
    yaml_content = """
    analysis_tasks:
      - name: old_task
        dataset: ds
        view: column_global
        default_metrics:
          - row_count
          - column_mean
    """
    config = yaml.safe_load(yaml_content)
    root = RootConfig.model_validate(config)
    
    # Should parse without errors
    assert len(root.analysis_tasks[0].default_metrics) == 2
```

**Estimated Tests:** 10-12 tests

## YAML Examples

### Example 1: Basic Parameterized Metrics

```yaml
# examples/ex_parameterized_metrics.yaml
data_sources:
  - name: validation_data
    files:
      - alias: users
        path: data/users.csv

analysis_tasks:
  - name: field_validation
    dataset: validation_data
    view: column_global
    
    default_metrics:
      - row_count
      - column_null_percentage
    
    column_metrics:
      - cols: ["email"]
        metrics:
          - name: regex_match
            parameters:
              pattern: "^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\\.[a-zA-Z]{2,}$"
              case_sensitive: false
      
      - cols: ["age"]
        metrics:
          - name: range_check
            parameters:
              min: 0
              max: 120
      
      - cols: ["score"]
        metrics:
          - name: column_percentile
            parameters:
              p: 95
      
      - cols: ["status"]
        metrics:
          - name: enum_check
            parameters:
              allowed_values: ["pending", "approved", "rejected"]
```

### Example 2: Mixed Simple and Parameterized

```yaml
analysis_tasks:
  - name: comprehensive_checks
    dataset: my_data
    view: column_global
    
    default_metrics:
      - row_count  # Simple
      - column_mean  # Simple
      - name: column_percentile  # Parameterized
        parameters:
          p: 99
    
    column_metrics:
      - cols: ["id"]
        metrics:
          - column_cardinality  # Simple
          - name: unique_key_check  # Parameterized
            parameters:
              columns: ["id"]
```

## Testing Strategy

### Unit Tests

1. **Config Parsing:**
   - Test simple string metrics parse correctly
   - Test parameterized dict metrics parse correctly
   - Test mixed format in same config
   - Test Pydantic validation catches malformed dicts

2. **Parameter Validation:**
   - Test required parameters validated
   - Test optional parameters use defaults
   - Test unknown parameters rejected
   - Test type mismatches caught
   - Test metrics without param_schema reject parameters

3. **Backward Compatibility:**
   - Test existing configs still load
   - Test string-only configs work
   - Test no breaking changes

### Integration Tests

1. Load example configs with parameterized metrics
2. Validate parse correctly
3. Verify error messages are helpful

## Risk Assessment

### Low Risk
- **Backward Compatibility:** Union type preserves string format
- **Pydantic Validation:** Catches errors at config load time

### Medium Risk
- **Type Validation Complexity:** Need to validate against param_schema
  - **Mitigation:** Comprehensive validation function with clear errors
- **Union Type Handling:** Pydantic needs custom validators
  - **Mitigation:** Use Pydantic's discriminated unions or custom validators

### Out of Scope (Task 3.2.4)
- **Parameter Injection:** How to pass parameters to metric callables
- **Evaluator Changes:** Using parameters during metric execution

## Acceptance Criteria

1. ✅ `MetricSpec` type supports both `str` and `ParameterizedMetric`
2. ✅ `AnalysisTask.default_metrics` accepts mixed format
3. ✅ `ColumnMetricRule.metrics` accepts mixed format
4. ✅ Config validation catches invalid parameters at load time
5. ✅ Helper functions parse metrics into (name, params) tuples
6. ✅ 10+ tests pass covering all scenarios
7. ✅ Backward compatible: existing string-based configs work unchanged
8. ✅ Example configs demonstrate parameterized metrics
9. ✅ Documentation updated with YAML examples
10. ✅ Ready for task 3.2.4 (parameter injection in evaluator)

## Success Metrics

- All existing config tests pass (backward compatibility)
- 10+ new tests added and passing
- Example configs validate successfully
- Clear error messages for invalid parameters
- Ready to implement parameter injection (3.2.4)

## References

- **ROADMAP Phase 3.2:** Metric Enhancements
- **Task 3.2.2:** param_schema in decorator (completed, foundation)
- **Task 3.2.4:** Parameter injection in evaluator (next step)
- **Pattern Reference:** Pydantic union types, FastAPI parameter handling
