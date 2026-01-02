# Planning Document: View Strategies Module Refactor (Task 4.1.1)

**Task ID:** 4.1.1  
**Objective:** Rename `view_strategies.py` to `views/strategies.py` and refactor module structure  
**Context:** Phase 4 (Views Simplification) - preparing for strategy aliases and improved organization  
**Dependencies:** 0.3.2 (completed - basic infrastructure)

---

## 1. Problem Analysis

### Current State
- **File:** `src/quivra/view_strategies.py` (406 lines)
  - Contains 5 strategy classes
  - Contains strategy option models (Pydantic)
  - Contains base ViewStrategy ABC
  - Contains `ALL_VIEW_STRATEGIES` registry dict
  - Contains `get_strategy()` factory function

- **Current Structure:**
  ```
  src/quivra/
    view_strategies.py    # All strategy code
    views.py              # Helper functions (_range, etc.)
  ```

- **Importers:**
  - `tests/unit/test_view_strategies.py` - direct import
  - Other modules likely import indirectly through `views.py` or via factory

### Goal
- **New Structure:**
  ```
  src/quivra/
    views/
      __init__.py         # Re-export public API for backward compatibility
      strategies.py       # Moved from view_strategies.py
    view_strategies.py    # Deprecated wrapper (for Phase 4.1.3)
    views.py              # Unchanged
  ```

### Gap
- Need to move code without breaking imports
- Must maintain backward compatibility temporarily
- Need to update internal imports
- Need to preserve all functionality

---

## 2. Design Decisions

### Module Organization
```python
# src/quivra/views/__init__.py
"""Views package for Quivra."""

# Import and re-export from strategies for convenience
from .strategies import (
    ViewStrategy,
    ALL_VIEW_STRATEGIES,
    get_strategy,
    # Strategy classes
    ColumnGlobalStrategy,
    SliceColumnIterativeStrategy,
    GroupedColumnIterativeStrategy,
    SliceAggregateStrategy,
    PredictorTargetCorrelationStrategy,
    # Option models
    ColumnGlobalOptions,
    SliceColumnIterativeOptions,
    GroupedColumnIterativeOptions,
    SliceAggregateOptions,
    PredictorTargetCorrelationOptions,
)

__all__ = [
    "ViewStrategy",
    "ALL_VIEW_STRATEGIES",
    "get_strategy",
    "ColumnGlobalStrategy",
    "SliceColumnIterativeStrategy",
    "GroupedColumnIterativeStrategy",
    "SliceAggregateStrategy",
    "PredictorTargetCorrelationStrategy",
    "ColumnGlobalOptions",
    "SliceColumnIterativeOptions",
    "GroupedColumnIterativeOptions",
    "SliceAggregateOptions",
    "PredictorTargetCorrelationOptions",
]
```

### Backward Compatibility Strategy
Keep `src/quivra/view_strategies.py` as a deprecated wrapper:
```python
# src/quivra/view_strategies.py
"""Deprecated: Use quivra.views.strategies instead."""

import warnings

# Re-export everything from new location
from .views.strategies import *  # noqa: F401, F403

warnings.warn(
    "quivra.view_strategies is deprecated. "
    "Use 'from quivra.views import strategies' or 'from quivra.views.strategies import ...' instead.",
    DeprecationWarning,
    stacklevel=2
)
```

### Import Updates
- Update internal imports in `src/quivra/` modules
- Keep test imports for now (will be updated in 4.1.3 with deprecation warnings)

---

## 3. Implementation Plan

### Phase 1: Create New Structure
1. Create `src/quivra/views/` directory
2. Create `src/quivra/views/__init__.py` with re-exports
3. Copy `src/quivra/view_strategies.py` → `src/quivra/views/strategies.py`
4. Update imports in `strategies.py` (relative imports)

### Phase 2: Update Internal Imports
1. Search for imports of `view_strategies` in `src/quivra/`
2. Update to use `from quivra.views import strategies` or `from quivra.views.strategies import ...`
3. Verify no internal code breaks

### Phase 3: Create Backward Compatibility Wrapper
1. Replace old `view_strategies.py` with deprecation wrapper
2. Import and re-export from new location
3. Add deprecation warning (for Phase 4.1.3)

### Phase 4: Testing
1. Run full test suite
2. Verify all tests pass
3. Check that imports work from both old and new locations
4. Test that deprecation warning fires (can be tested in 4.1.3)

---

## 4. Testing Strategy

### Verification Steps
1. **Import Compatibility:**
   ```python
   # Old style (deprecated)
   from quivra.view_strategies import ViewStrategy, get_strategy
   
   # New style
   from quivra.views import strategies
   from quivra.views.strategies import ViewStrategy, get_strategy
   ```

2. **Functional Tests:**
   - All existing tests in `tests/unit/test_view_strategies.py` pass
   - All integration tests pass
   - No regression in functionality

3. **Coverage:**
   - Ensure no code is lost in the move
   - Verify line count matches (406 lines → strategies.py)

### Test Run
```bash
pytest tests/ -v
pytest tests/unit/test_view_strategies.py -v
pytest tests/integration/ -v
```

---

## 5. Success Criteria

1. ✅ `src/quivra/views/strategies.py` contains all strategy code
2. ✅ `src/quivra/views/__init__.py` re-exports public API
3. ✅ Old `view_strategies.py` exists as compatibility wrapper
4. ✅ All tests pass without modification
5. ✅ No broken imports in codebase
6. ✅ Code is identical (just moved, not changed)

---

## 6. Open Questions

1. **Should we update tests now or in 4.1.3?**
   - Decision: Keep test imports unchanged for now, update in 4.1.3 with deprecation handling

2. **Should we add deprecation warning in 4.1.1 or 4.1.3?**
   - Decision: Add warning in wrapper now, but task 4.1.3 will formally document it

3. **Update __init__.py in quivra/ to import from views/?**
   - Decision: Check if `__init__.py` exports strategies, update if needed

---

## 7. Risks and Mitigations

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| Import errors in production | Low | High | Keep compatibility wrapper, test thoroughly |
| Tests break | Low | Medium | Run full suite before committing |
| Missing exports | Low | Medium | Use __all__ to ensure completeness |
| Code divergence | Low | Low | Use git mv to preserve history |

---

## Next Steps
1. Create `src/quivra/views/` directory structure
2. Move code with proper imports
3. Create backward compatibility wrapper
4. Run test suite
5. Commit with clear message
