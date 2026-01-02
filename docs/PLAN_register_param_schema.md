# Planning Document: Add param_schema to @register Decorator

**Task ID:** 3.2.2  
**Complexity:** Medium  
**Priority:** Should  
**Owner:** A1  
**Dependencies:** 3.2.1 (completed)

## Objective

Enhance the `@register` decorator to accept an optional `param_schema` parameter that defines the expected parameters for parameterized metrics, enabling metrics like `RegexMatch(pattern=...)`, `RangeCheck(min=..., max=...)`, and `ColumnPercentile(p=95)`.

## Current State Analysis

### Existing Implementation (from 3.2.1)
- **MetricMetadata dataclass** with fields: `callable`, `name`, `description`
- **@register decorator** supports `description` parameter
- **Decorator patterns:** Both `@register` and `@register(...)` work
- **No parameter support:** Metrics are called with fixed signatures `(df, column)`

### Gap Analysis
- No way to specify required/optional parameters for metrics
- No validation of parameter types or values
- No mechanism to inject parameters from config into metric calls
- Config model doesn't support metric parameters in YAML

## Requirements

### Functional Requirements
1. Accept `param_schema` parameter in `@register` decorator
2. Store parameter schema in `MetricMetadata`
3. Validate parameter schema structure (dict with type/required info)
4. Support basic types: str, int, float, bool, list, dict
5. Support required vs optional parameters with defaults
6. Display parameter schema in `--list-metrics` output
7. Future: Enable config to pass parameters to metrics (task 3.2.3)

### Non-Functional Requirements
- **Backward Compatibility:** Metrics without param_schema work unchanged
- **Type Safety:** Proper type hints for param_schema
- **Documentation:** Clear examples of parameterized metric usage
- **Extensibility:** Schema format works for future validation enhancements

## Design

### 1. Parameter Schema Format

**Schema Structure:**
```python
param_schema = {
    "pattern": {
        "type": str,
        "required": True,
        "description": "Regex pattern to match",
    },
    "flags": {
        "type": int,
        "required": False,
        "default": 0,
        "description": "Regex flags (e.g., re.IGNORECASE)",
    }
}
```

**Field Specifications:**
- `type`: Python type (str, int, float, bool, list, dict)
- `required`: Boolean indicating if parameter must be provided
- `default`: Default value if not required (used when parameter omitted)
- `description`: Human-readable parameter description
- Future: `validator`, `choices`, `min`, `max` for advanced validation

### 2. MetricMetadata Enhancement

**Current:**
```python
@dataclass
class MetricMetadata:
    callable: Callable
    name: str
    description: Optional[str] = None
```

**Enhanced:**
```python
@dataclass
class MetricMetadata:
    callable: Callable
    name: str
    description: Optional[str] = None
    param_schema: Optional[Dict[str, Dict[str, Any]]] = None  # NEW
    # Future: category, capabilities, etc.
```

### 3. Decorator Signature Enhancement

**Current:**
```python
def register(cls_or_fn=None, *, description: Optional[str] = None):
    ...
```

**Enhanced:**
```python
def register(
    cls_or_fn=None,
    *,
    description: Optional[str] = None,
    param_schema: Optional[Dict[str, Dict[str, Any]]] = None
):
    """
    Usage:
        # Without parameters
        @register
        def row_count(df):
            ...
        
        # With description only
        @register(description="Count rows")
        def row_count(df):
            ...
        
        # With param_schema
        @register(
            description="Match regex pattern",
            param_schema={
                "pattern": {"type": str, "required": True, "description": "Regex pattern"}
            }
        )
        def regex_match(df, column, pattern):
            ...
    """
```

### 4. Schema Validation

**Validation Logic:**
```python
def _validate_param_schema(schema: Dict[str, Dict[str, Any]], metric_name: str) -> None:
    """Validate param_schema structure."""
    if not isinstance(schema, dict):
        raise ConfigError(f"Metric '{metric_name}': param_schema must be a dict")
    
    for param_name, param_def in schema.items():
        if not isinstance(param_def, dict):
            raise ConfigError(
                f"Metric '{metric_name}': param_schema['{param_name}'] must be a dict"
            )
        
        # Check required fields
        if "type" not in param_def:
            raise ConfigError(
                f"Metric '{metric_name}': param_schema['{param_name}'] missing 'type'"
            )
        
        # Validate type is a valid Python type
        param_type = param_def["type"]
        valid_types = (str, int, float, bool, list, dict)
        if param_type not in valid_types:
            raise ConfigError(
                f"Metric '{metric_name}': param '{param_name}' has invalid type {param_type}. "
                f"Must be one of: {valid_types}"
            )
        
        # Check required field
        if "required" in param_def and not isinstance(param_def["required"], bool):
            raise ConfigError(
                f"Metric '{metric_name}': param '{param_name}' 'required' must be bool"
            )
        
        # Check default exists if not required
        is_required = param_def.get("required", False)
        if not is_required and "default" not in param_def:
            raise ConfigError(
                f"Metric '{metric_name}': param '{param_name}' is optional but has no default"
            )
```

### 5. CLI Display Enhancement

**Current Output (--list-metrics):**
```
Metric Name    | Description                | Capabilities
row_count      | Count rows in DataFrame    | None
```

**Enhanced Output:**
```
Metric Name       | Description                      | Parameters              | Capabilities
row_count         | Count rows in DataFrame          | None                    | None
regex_match       | Match regex pattern              | pattern (str, required) | None
column_percentile | Calculate percentile value       | p (int, default=95)     | None
```

**Implementation:**
```python
def _format_param_schema(schema: Optional[Dict]) -> str:
    """Format param_schema for display."""
    if not schema:
        return "[dim]None[/dim]"
    
    params = []
    for name, spec in schema.items():
        required = spec.get("required", False)
        param_type = spec["type"].__name__
        if required:
            params.append(f"{name} ({param_type}, required)")
        else:
            default = spec.get("default", "?")
            params.append(f"{name} ({param_type}, default={default})")
    
    return ", ".join(params)
```

## Implementation Steps

### Step 1: Enhance MetricMetadata
**File:** `src/quivra/registry.py`

1. Add `param_schema` field to `MetricMetadata` dataclass
2. Import `Any` from typing for schema values

**Estimated LOC:** ~5 lines

### Step 2: Add Schema Validation Function
**File:** `src/quivra/registry.py`

1. Create `_validate_param_schema()` function
2. Validate structure, types, required/default consistency
3. Call from `register` decorator before storing metadata

**Estimated LOC:** ~40 lines

### Step 3: Enhance register Decorator
**File:** `src/quivra/registry.py`

1. Add `param_schema` parameter to decorator signature
2. Call `_validate_param_schema()` if schema provided
3. Store schema in `MetricMetadata`
4. Update docstring with parameterized metric examples

**Estimated LOC:** ~15 lines modified

### Step 4: Update CLI Display
**File:** `src/quivra/cli/main.py`

1. Add "Parameters" column to metrics table
2. Implement `_format_param_schema()` helper
3. Call helper in `_print_available_metrics()`

**Estimated LOC:** ~25 lines added

### Step 5: Add Comprehensive Tests
**File:** `tests/unit/test_registry.py`

1. Test registering metric with param_schema
2. Test schema validation (invalid types, missing fields)
3. Test required vs optional parameters
4. Test default values
5. Test schema storage and retrieval
6. Test backward compatibility (no schema)
7. Test CLI display with parameters

**New Tests:** 8-10 tests

### Step 6: Create Example Parameterized Metric (Optional)
**File:** `src/metrics/validity_checks.py`

Create a demonstration metric:
```python
@register(
    description="Check if values match regex pattern",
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
def regex_match(df_slice: pl.LazyFrame, column: str, pattern: str, case_sensitive: bool = True) -> float:
    """Calculate percentage of values matching regex pattern.
    
    Args:
        df_slice: LazyFrame containing the data
        column: Column name to check
        pattern: Regex pattern to match
        case_sensitive: Whether to perform case-sensitive matching
    
    Returns:
        Percentage of non-null values matching the pattern (0-100)
    """
    import re
    flags = 0 if case_sensitive else re.IGNORECASE
    # ... implementation
```

**Estimated LOC:** ~30 lines

## Testing Strategy

### Unit Tests

```python
def test_register_with_param_schema():
    """Test registering metric with valid param_schema."""
    @register(
        description="Test metric",
        param_schema={
            "threshold": {"type": int, "required": True, "description": "Threshold value"}
        }
    )
    def test_metric(df, threshold):
        return threshold
    
    metadata = registry.get_metric_metadata("test_metric")
    assert metadata.param_schema is not None
    assert "threshold" in metadata.param_schema
    assert metadata.param_schema["threshold"]["type"] == int


def test_param_schema_validation_missing_type():
    """Test that schema validation catches missing 'type' field."""
    with pytest.raises(ConfigError, match="missing 'type'"):
        @register(
            param_schema={
                "bad_param": {"required": True}  # Missing 'type'
            }
        )
        def bad_metric(df):
            pass


def test_param_schema_validation_invalid_type():
    """Test that schema validation rejects invalid types."""
    with pytest.raises(ConfigError, match="invalid type"):
        @register(
            param_schema={
                "bad_param": {"type": bytes, "required": True}  # bytes not supported
            }
        )
        def bad_metric(df):
            pass


def test_param_schema_optional_without_default():
    """Test that optional params must have defaults."""
    with pytest.raises(ConfigError, match="optional but has no default"):
        @register(
            param_schema={
                "opt_param": {"type": int, "required": False}  # No default
            }
        )
        def bad_metric(df):
            pass


def test_param_schema_required_parameter():
    """Test required parameter specification."""
    @register(
        param_schema={
            "value": {"type": str, "required": True, "description": "Required value"}
        }
    )
    def req_metric(df, value):
        return value
    
    metadata = registry.get_metric_metadata("req_metric")
    assert metadata.param_schema["value"]["required"] is True
    assert "default" not in metadata.param_schema["value"]


def test_param_schema_optional_with_default():
    """Test optional parameter with default value."""
    @register(
        param_schema={
            "size": {"type": int, "required": False, "default": 10, "description": "Size"}
        }
    )
    def opt_metric(df, size=10):
        return size
    
    metadata = registry.get_metric_metadata("opt_metric")
    assert metadata.param_schema["size"]["required"] is False
    assert metadata.param_schema["size"]["default"] == 10


def test_param_schema_multiple_parameters():
    """Test metric with multiple parameters of different types."""
    @register(
        param_schema={
            "threshold": {"type": float, "required": True, "description": "Threshold"},
            "direction": {"type": str, "required": False, "default": "above", "description": "Direction"},
            "inclusive": {"type": bool, "required": False, "default": True, "description": "Inclusive"}
        }
    )
    def multi_param_metric(df, threshold, direction="above", inclusive=True):
        return (threshold, direction, inclusive)
    
    metadata = registry.get_metric_metadata("multi_param_metric")
    assert len(metadata.param_schema) == 3
    assert metadata.param_schema["threshold"]["required"] is True
    assert metadata.param_schema["direction"]["default"] == "above"
    assert metadata.param_schema["inclusive"]["type"] == bool


def test_cli_display_with_param_schema(capsys):
    """Test that --list-metrics displays parameter information."""
    # This would be an integration test that calls _print_available_metrics()
    # and checks that parameter info appears in output
    pass
```

### Manual Testing

```bash
# Test CLI display
quivra --list-metrics

# Should show parameter info for parameterized metrics
# Verify formatting is readable

# Test backward compatibility
quivra -c examples/basic_config.yaml
# Should work with non-parameterized metrics
```

## Risk Assessment

### Low Risk
- **Backward Compatibility:** Schema is optional, existing metrics unaffected
- **Validation:** Catches errors at registration time (startup), not runtime

### Medium Risk
- **Schema Complexity:** Balance between flexible schema and simple usage
  - **Mitigation:** Start simple, add features incrementally
- **Type System:** Python's dynamic typing vs schema enforcement
  - **Mitigation:** Use basic type checks, defer complex validation to task 3.2.3

### Challenges
1. **Parameter Injection:** This task only defines schema, not injection mechanism
   - **Solution:** Task 3.2.3 will handle config → parameter injection
2. **Type Validation:** Schema stores types but doesn't enforce at call time
   - **Solution:** Acceptable for now, full validation in future tasks

## Out of Scope (Future Tasks)

**Task 3.2.3:** Config model changes to support parameters in YAML
```yaml
analysis_tasks:
  - name: validation
    metrics:
      - name: regex_match
        parameters:
          pattern: "^[A-Z]{3}$"
          case_sensitive: false
```

**Task 3.2.4:** Parameter injection in evaluator
- Extract parameters from config
- Validate against schema
- Inject into metric calls

**Future Enhancements:**
- Advanced validation (min/max, choices, custom validators)
- Parameter type coercion
- Schema versioning

## Acceptance Criteria

1. ✅ `@register` decorator accepts `param_schema` parameter
2. ✅ `param_schema` stored in `MetricMetadata`
3. ✅ Schema validation catches malformed schemas at registration
4. ✅ `--list-metrics` displays parameter information
5. ✅ Backward compatibility: metrics without schema work unchanged
6. ✅ 8+ new tests pass covering validation and storage
7. ✅ Type hints correct, mypy passes
8. ✅ Documentation updated with examples

## Success Metrics

- All existing tests pass (backward compatibility)
- 8+ new tests added and passing
- `--list-metrics` shows parameter info for new metrics
- Ready for task 3.2.3 (config model enhancement)
- Unblocks tasks 3.3.5-3.3.9 (parameterized metric implementations)

## References

- **ROADMAP Phase 3.2:** Metric Enhancements
- **Task 3.2.1:** Description parameter (completed, foundation for this work)
- **Task 3.2.3:** Config model for parameters (next step)
- **Tasks 3.3.5-3.3.9:** Parameterized metric implementations
- **Pattern Reference:** FastAPI's parameter validation, Pydantic schemas
