# Planning Doc: Refactor ThresholdRule as Standard Validators (11.8.3)

**Author**: A2
**Status**: In Progress
**Complexity**: Medium
**Tasks**: 11.8.3

---

## Objective

Refactor the existing `ThresholdRule` (min/max/eq) system to integrate with the new `Validator` protocol, enabling:
1. ThresholdRule validation via the pluggable validator architecture
2. Backward compatibility with existing YAML configs
3. Future extensibility with custom validators

## Current Implementation

### ThresholdRule Model
```python
# src/quivra/config/models.py
class ThresholdRule(BaseModel):
    min: float | None = None
    max: float | None = None
    eq: float | None = None
```

### check_thresholds Function
```python
# src/quivra/validation/thresholds.py
def check_thresholds(
    results: list[dict[str, Any]],
    thresholds: dict[str, ThresholdRule],
    column_thresholds: dict[str, dict[str, ThresholdRule]],
) -> list[ThresholdViolation]:
    # Iterates through results and checks min/max/eq
```

## Proposed Design

### 1. ThresholdRuleValidator Class

Create a validator class that wraps ThresholdRule and uses the Validator protocol:

```python
# src/quivra/validation/builtin_validators.py

class ThresholdRuleValidator:
    """Validator that wraps a ThresholdRule for the new Validator protocol."""
    
    def __init__(
        self,
        min_value: float | None = None,
        max_value: float | None = None,
        eq_value: float | None = None,
    ) -> None:
        self.min_value = min_value
        self.max_value = max_value
        self.eq_value = eq_value
    
    @classmethod
    def from_rule(cls, rule: ThresholdRule) -> "ThresholdRuleValidator":
        """Create from a ThresholdRule model."""
        return cls(
            min_value=rule.min,
            max_value=rule.max,
            eq_value=rule.eq,
        )
    
    @property
    def name(self) -> str:
        return "threshold"
    
    def validate(
        self,
        metric_name: str,
        value: Any,
        context: dict[str, Any],
    ) -> ValidationOutcome:
        # Validate against min, max, eq
```

### 2. Update check_thresholds to Use Validators

The `check_thresholds` function will be updated to internally use validators:

```python
def check_thresholds(
    results: list[dict[str, Any]],
    thresholds: dict[str, ThresholdRule],
    column_thresholds: dict[str, dict[str, ThresholdRule]],
) -> list[ThresholdViolation]:
    # Convert ThresholdRules to validators
    # Use validator protocol internally
    # Return ThresholdViolation for backward compatibility
```

### 3. New validate_with_validators Function

Add a new function that works directly with validators:

```python
def validate_with_validators(
    results: list[dict[str, Any]],
    validators: list[Validator],
    metric_filter: str | None = None,
) -> list[ValidationOutcome]:
    """Validate results using the new Validator protocol."""
```

## File Structure

```
src/quivra/validation/
├── __init__.py        # Updated exports
├── builtin_validators.py  # Add ThresholdRuleValidator
├── thresholds.py      # Updated to use validators internally
└── validators.py      # Already exists
```

## Backward Compatibility

✅ **Fully backward compatible**:
- Existing `check_thresholds()` function signature unchanged
- Existing `ThresholdRule` model unchanged
- Existing YAML configs work as before
- `ThresholdViolation` return type preserved

## New Public API

```python
from quivra.validation import (
    # New additions
    ThresholdRuleValidator,
    validate_with_validators,
)
```

## Implementation Steps

1. Add `ThresholdRuleValidator` to `builtin_validators.py`
2. Register `threshold` validator in registry
3. Add `validate_with_validators()` function
4. Update `check_thresholds()` to use validators internally
5. Add tests for new functionality
6. Update `__init__.py` exports

## Checklist

- [ ] Add ThresholdRuleValidator class
- [ ] Register in validator registry
- [ ] Add validate_with_validators function  
- [ ] Update check_thresholds internally
- [ ] Add unit tests
- [ ] Update __init__.py exports
- [ ] Run existing tests to verify backward compat
