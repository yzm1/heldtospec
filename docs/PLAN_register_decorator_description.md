# Planning Document: Enhance @register Decorator with Description Parameter

**Task ID:** 3.2.1  
**Complexity:** Medium  
**Priority:** Should  
**Owner:** A1  

## Objective

Enhance the `@register` decorator in `src/quivra/registry.py` to accept an optional `description` parameter, allowing metric developers to provide explicit, concise descriptions instead of relying on docstring parsing.

## Current State Analysis

### Existing Implementation
- **Registry Storage:** Simple dict `{metric_name: callable}`
- **Description Source:** Extracted from metric docstring first line via `__doc__` attribute
- **CLI Display:** `--list-metrics` reads `__doc__` from wrapped callable
- **Limitations:**
  - Docstrings can be verbose or poorly formatted
  - No explicit separation between public description and internal documentation
  - Description logic duplicated in CLI code

### Current Flow
1. Metric defined with `@register` decorator
2. Decorator wraps callable with error handler (`_catch_and_log_metric`)
3. Registry stores `{name: wrapped_callable}`
4. CLI retrieves metrics, extracts first line of `__doc__` for display

## Requirements

### Functional Requirements
1. Accept optional `description` parameter in `@register` decorator
2. Store description metadata alongside callable in registry
3. Fallback to docstring parsing if description not provided (backward compatibility)
4. Update CLI to use stored description instead of parsing docstring
5. Maintain existing behavior for metrics without explicit description

### Non-Functional Requirements
- **Backward Compatibility:** Existing metrics without description parameter must work unchanged
- **Performance:** No measurable overhead in metric registration or retrieval
- **Type Safety:** Proper type hints for new parameter
- **Documentation:** Clear examples of new usage pattern

## Design

### 1. Registry Data Structure Enhancement

**Current:**
```python
_REGISTRY: dict[str, Callable] = {}
```

**Proposed:**
```python
from dataclasses import dataclass
from typing import Optional

@dataclass
class MetricMetadata:
    """Metadata for a registered metric."""
    callable: Callable
    name: str
    description: Optional[str] = None
    # Future: param_schema, category, tags, etc.

_REGISTRY: dict[str, MetricMetadata] = {}
```

**Benefits:**
- Extensible for future enhancements (task 3.2.2: param_schema)
- Clear separation of concerns
- Easy to add new metadata fields without breaking changes

### 2. Decorator Signature Enhancement

**Current:**
```python
def register(cls_or_fn):
    ...
```

**Proposed:**
```python
def register(
    cls_or_fn=None,
    *,
    description: Optional[str] = None
):
    """
    Decorator to register a metric with optional metadata.
    
    Usage:
        # Without description (backward compatible)
        @register
        def my_metric(df):
            ...
        
        # With description
        @register(description="Count rows in DataFrame")
        def row_count(df):
            ...
    """
    ...
```

**Implementation Pattern:**
- Support both `@register` and `@register(description="...")` syntax
- Use decorator factory pattern when parameters provided
- Maintain backward compatibility with existing usage

### 3. Backward Compatibility Strategy

**Fallback Logic:**
1. Check if explicit description provided → use it
2. Otherwise, check metric's `__doc__` attribute → parse first line
3. If no docstring, use generic placeholder: "No description available"

**Migration Path:**
- Existing metrics work unchanged (no action required)
- New metrics can optionally use description parameter
- Eventually deprecate docstring parsing (v2.0+)

### 4. CLI Display Enhancement

**Current Implementation:**
```python
# src/quivra/cli/main.py: _print_available_metrics()
doc = getattr(orig_item, "__doc__", "")
desc_lines = doc.strip().split("\n")
first_line = desc_lines[0] if desc_lines else "No description."
```

**Enhanced Implementation:**
```python
# Get metadata from registry
metadata = registry.get_metric_metadata(name)
description = metadata.description or "No description available"
```

## Implementation Steps

### Step 1: Update Registry Module
**File:** `src/quivra/registry.py`

1. Create `MetricMetadata` dataclass at top of file
2. Update `_REGISTRY` type annotation to `dict[str, MetricMetadata]`
3. Enhance `register` decorator:
   - Add `description` parameter
   - Implement decorator factory pattern
   - Extract description from docstring as fallback
   - Store `MetricMetadata` instead of raw callable
4. Update `metric(name)` function to return `metadata.callable`
5. Add `get_metric_metadata(name) -> MetricMetadata` function
6. Update `get_all_metrics()` to return dict of callables (maintain compatibility)
7. Add `get_all_metadata() -> dict[str, MetricMetadata]` for CLI use

**Estimated LOC:** ~60 lines added/modified

### Step 2: Update CLI Display
**File:** `src/quivra/cli/main.py`

1. Import `get_all_metadata` from registry
2. Update `_print_available_metrics()`:
   - Call `registry.get_all_metadata()` instead of `get_all_metrics()`
   - Use `metadata.description` directly
   - Remove docstring parsing logic
   - Keep capability extraction logic

**Estimated LOC:** ~15 lines modified

### Step 3: Update Test Suite
**File:** `tests/unit/test_registry.py`

1. Test registering metric without description (backward compat)
2. Test registering metric with explicit description
3. Test description stored correctly in metadata
4. Test `get_metric_metadata()` returns correct data
5. Test fallback to docstring parsing
6. Test `get_all_metadata()` returns all metrics

**New Tests:** 6-8 tests

### Step 4: Update Example Metrics (Optional)
**Files:** `src/metrics/*.py`

Optionally update 2-3 example metrics to demonstrate new pattern:
```python
@register(description="Calculate mean value of numeric column")
def column_mean(df_slice: pl.LazyFrame, column: str) -> float:
    ...
```

## Testing Strategy

### Unit Tests
- `test_register_without_description()`: Backward compatibility
- `test_register_with_description()`: New feature
- `test_description_from_docstring_fallback()`: Fallback logic
- `test_get_metric_metadata()`: Metadata retrieval
- `test_get_all_metadata()`: Bulk retrieval
- `test_decorator_factory_pattern()`: Both `@register` and `@register(...)`

### Integration Tests
- Test `--list-metrics` displays descriptions correctly
- Test metrics with and without descriptions work in pipeline

### Manual Testing
```bash
# Test CLI display
quivra --list-metrics

# Verify descriptions appear correctly
# Verify existing metrics still work
quivra -c examples/basic_config.yaml
```

## Risk Assessment

### Low Risk
- **Backward Compatibility:** Design maintains full compatibility with existing metrics
- **Performance:** Minimal overhead (single dataclass wrapper)

### Medium Risk
- **Migration Effort:** Large codebase might have many metrics to update
  - **Mitigation:** Make description optional, no forced migration

### Challenges
1. **Decorator Pattern Complexity:** Supporting both `@register` and `@register(...)`
   - **Solution:** Use decorator factory pattern with `cls_or_fn=None` check
2. **Type Hints:** Complex decorator typing
   - **Solution:** Use `ParamSpec` and `TypeVar` for proper typing

## Acceptance Criteria

1. ✅ `@register` decorator accepts optional `description` parameter
2. ✅ Descriptions stored in `MetricMetadata` dataclass
3. ✅ `--list-metrics` displays explicit descriptions when available
4. ✅ Fallback to docstring parsing when description not provided
5. ✅ All existing metrics work unchanged (backward compatible)
6. ✅ New tests pass (6+ tests added)
7. ✅ Type hints correct and mypy passes
8. ✅ Documentation updated with examples

## Future Extensions (Out of Scope)

- **Task 3.2.2:** Add `param_schema` to MetricMetadata for parameterized metrics
- **Task 3.5.1:** Add `category` field (completeness, validity, consistency)
- **Task 3.5.2:** Add `capabilities` field to MetricMetadata
- **Phase 5:** Auto-generate docs from MetricMetadata

## References

- **ROADMAP Phase 3.2:** Metric Enhancements
- **Related Tasks:** 3.2.2 (param_schema), 3.5.1 (categories), 5.1.4 (METRICS.md)
- **Pattern Reference:** Django's `@register` decorator in admin
