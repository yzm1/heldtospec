# Plan: Update AnalysisTask to Accept Validators (11.8.4)

## Task Description
Update `AnalysisTask` to accept a list of validators alongside existing thresholds, enabling the new Validator protocol for metric validation while maintaining backward compatibility.

## Dependencies
- **11.8.3** (Completed): ThresholdRuleValidator and validate_results API

## Current State

### AnalysisTask Validation Fields
```python
class AnalysisTask(BaseModel):
    # Existing threshold-based validation
    thresholds: dict[str, ThresholdRule] = Field(default_factory=dict)
    column_thresholds: dict[str, dict[str, ThresholdRule]] = Field(default_factory=dict)
```

### Current Validation Flow
1. Metrics computed → results list of dicts
2. `check_thresholds(results, thresholds, column_thresholds)` called
3. Returns `list[ThresholdViolation]`

## Design

### Option A: Parallel Validators Field (Recommended)
Add a new `validators` field alongside existing thresholds:

```python
class AnalysisTask(BaseModel):
    # Legacy thresholds (backward compatible)
    thresholds: dict[str, ThresholdRule] = Field(default_factory=dict)
    column_thresholds: dict[str, dict[str, ThresholdRule]] = Field(default_factory=dict)
    
    # New validator configuration (11.8.4)
    validators: dict[str, ValidatorConfig] | None = Field(
        default=None,
        description="Metric-to-validator mappings using the Validator protocol"
    )
    column_validators: dict[str, dict[str, ValidatorConfig]] | None = Field(
        default=None,
        description="Column-specific validator configurations"
    )
```

**Pros:**
- Full backward compatibility
- Clear separation between legacy and new systems
- Can migrate gradually

**Cons:**
- Two parallel systems to maintain
- Potential confusion about which to use

### Option B: Unified Validation Field
Replace thresholds with a unified validation field:

```python
class ValidationSpec(BaseModel):
    """Unified validation specification."""
    type: str = "threshold"  # "threshold", "range", "equals", custom...
    params: dict[str, Any] = Field(default_factory=dict)

class AnalysisTask(BaseModel):
    validations: dict[str, ValidationSpec | ThresholdRule] = Field(
        default_factory=dict
    )
```

**Pros:**
- Single field for all validation
- Cleaner API going forward

**Cons:**
- Requires migration path for existing configs
- Breaking change if not handled carefully

### Decision: Option A (Parallel Fields)
Rationale: 
- Maintaining backward compatibility is critical
- ThresholdRule is widely used in existing configs
- Can deprecate thresholds later after validators prove stable

## Implementation Plan

### 1. Define ValidatorConfig Model
```python
class ValidatorConfig(BaseModel):
    """Configuration for a pluggable validator."""
    type: str  # Validator name from registry: "min", "max", "range", "equals", "threshold"
    params: dict[str, Any] = Field(default_factory=dict)
    
    def create_validator(self) -> Validator:
        """Create validator instance from config."""
        return get_validator(self.type, **self.params)
```

### 2. Update AnalysisTask Model
```python
class AnalysisTask(BaseModel):
    # ... existing fields ...
    
    # New validator fields (11.8.4)
    validators: dict[str, ValidatorConfig] | None = Field(
        default=None,
        description="Mapping of metric names to validator configurations"
    )
    column_validators: dict[str, dict[str, ValidatorConfig]] | None = Field(
        default=None,
        description="Column-specific validator configurations: {column: {metric: config}}"
    )
```

### 3. Add Method to Get Effective Validators
```python
def get_effective_validators(self) -> tuple[
    dict[str, Validator],
    dict[str, dict[str, Validator]]
]:
    """Get validators, merging thresholds as ThresholdRuleValidators.
    
    Returns:
        Tuple of (global_validators, column_validators)
    """
    global_validators: dict[str, Validator] = {}
    column_validators: dict[str, dict[str, Validator]] = {}
    
    # Convert thresholds to ThresholdRuleValidators
    for metric, rule in self.thresholds.items():
        global_validators[metric] = ThresholdRuleValidator.from_rule(rule)
    
    for col, metrics in self.column_thresholds.items():
        column_validators[col] = {}
        for metric, rule in metrics.items():
            column_validators[col][metric] = ThresholdRuleValidator.from_rule(rule)
    
    # Overlay explicit validators (override thresholds if conflict)
    if self.validators:
        for metric, config in self.validators.items():
            global_validators[metric] = config.create_validator()
    
    if self.column_validators:
        for col, metrics in self.column_validators.items():
            if col not in column_validators:
                column_validators[col] = {}
            for metric, config in metrics.items():
                column_validators[col][metric] = config.create_validator()
    
    return global_validators, column_validators
```

### 4. Update Validation Pipeline
Modify the pipeline executor or validation module to use validators:

```python
# In pipeline execution
global_validators, column_validators = task.get_effective_validators()
outcomes = validate_results(results, global_validators, column_validators)

# Convert outcomes to ThresholdViolations for backward compat
violations = outcomes_to_violations(outcomes)
```

### 5. YAML Config Example
```yaml
analysis_tasks:
  - name: validate_orders
    dataset: orders
    scope: each_column
    default_metrics: [null_count, distinct_count]
    
    # Legacy thresholds (still supported)
    thresholds:
      null_count:
        max: 0.05
    
    # New validators (11.8.4)
    validators:
      distinct_count:
        type: range
        params:
          min_value: 10
          max_value: 1000
      
    column_validators:
      email:
        null_count:
          type: equals
          params:
            expected: 0
```

## Files to Modify

| File | Changes |
|------|---------|
| `src/quivra/config/models.py` | Add ValidatorConfig, update AnalysisTask |
| `src/quivra/validation/__init__.py` | Export ValidatorConfig if needed |
| `tests/unit/test_config_models.py` | Add tests for new fields |
| `tests/unit/test_validators.py` | Add integration tests |
| `docs/CONFIG_REFERENCE.md` | Document new validators field |

## Testing Strategy

1. **Unit tests for ValidatorConfig**
   - Test create_validator() with various types
   - Test error handling for unknown types

2. **Unit tests for AnalysisTask.get_effective_validators()**
   - Test threshold-only config
   - Test validators-only config
   - Test mixed config (validators override thresholds)
   - Test column-specific validators

3. **Integration test**
   - End-to-end validation with new validators in YAML config

## Backward Compatibility

- All existing configs with `thresholds` continue to work unchanged
- New `validators` field is optional (defaults to None)
- Thresholds are internally converted to ThresholdRuleValidators
- Explicit validators take precedence over threshold-derived validators

## Migration Path

Future deprecation (not in this task):
1. Add deprecation warning when `thresholds` is used
2. Provide migration tool to convert thresholds to validators
3. Remove `thresholds` in next major version

## Risks & Mitigations

| Risk | Mitigation |
|------|-----------|
| Config parsing failures | Extensive validation tests |
| Performance regression | Benchmark before/after |
| User confusion | Clear documentation |

## Success Criteria

- [ ] ValidatorConfig model implemented
- [ ] AnalysisTask.validators field added
- [ ] AnalysisTask.column_validators field added
- [ ] get_effective_validators() method implemented
- [ ] All existing tests pass
- [ ] New unit tests for validator integration
- [ ] Documentation updated
