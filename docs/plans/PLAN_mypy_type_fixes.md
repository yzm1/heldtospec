# Plan: Fix mypy Type Errors (Task 19.2.2)

**Created**: 2026-01-20  
**Author**: A4  
**Complexity**: High  
**Target**: Reduce mypy errors from 687 to 0

---

## Current State

- **Total Errors**: 687 errors in 104 files
- **Checked**: 224 source files

### Error Types (Top 10)

| Error Type | Count | Description |
|------------|-------|-------------|
| `[attr-defined]` | 184 | Accessing undefined attributes |
| `[no-untyped-def]` | 142 | Missing type annotations |
| `[operator]` | 91 | Invalid operator usage |
| `[call-arg]` | 70 | Wrong arguments to function |
| `[union-attr]` | 42 | Attribute access on union type |
| `[assignment]` | 30 | Type mismatch in assignment |
| `[return-value]` | 18 | Wrong return type |
| `[arg-type]` | 14 | Wrong argument type |
| `[no-any-return]` | 9 | Returning Any |
| `[import-untyped]` | 3 | Importing untyped module |

### Most Problematic Files (Top 15)

| File | Errors | Priority |
|------|--------|----------|
| `profile/analyzers/temporal.py` | 67 | High |
| `ingest/core.py` | 50 | High |
| `generate/strategies/temporal.py` | 35 | Medium |
| `generate/strategies/numeric.py` | 32 | Medium |
| `config/loader.py` | 30 | High |
| `health/status.py` | 29 | Medium |
| `resources.py` | 26 | Medium |
| `ingest/plugins.py` | 26 | Medium |
| `errors.py` | 26 | High |
| `cli/main.py` | 26 | High |
| `contracts/mapper.py` | 25 | Medium |
| `health/server.py` | 19 | Low |
| `cli/watch.py` | 19 | Medium |
| `evaluator.py` | 18 | High |
| `validator.py` | 14 | High |

---

## Strategy

### Phase 1: Quick Wins (Low Hanging Fruit)

1. **Add return type annotations** - Fix `[no-untyped-def]` errors
2. **Add type annotations to function args** - Same category
3. **Fix obvious type mismatches** - `[assignment]` errors

### Phase 2: Core Module Fixes

Focus on high-priority files that are core to the application:
1. `errors.py` - Exception hierarchy (26 errors)
2. `config/loader.py` - Config loading (30 errors)
3. `evaluator.py` - Core evaluation (18 errors)
4. `validator.py` - Validation (14 errors)
5. `cli/main.py` - CLI entry point (26 errors)

### Phase 3: Data Processing Fixes

1. `ingest/core.py` - Data ingestion (50 errors)
2. `ingest/plugins.py` - Plugin loading (26 errors)
3. `profile/analyzers/temporal.py` - Temporal analysis (67 errors)

### Phase 4: Infrastructure Fixes

1. `health/status.py` - Health checks (29 errors)
2. `resources.py` - Resource management (26 errors)
3. `generate/strategies/*.py` - Data generation (67 combined)

---

## Immediate Actions

### Action 1: Fix `errors.py` (26 errors)

Most errors are missing type annotations on exception `__init__` methods:
- Add `-> None` return type to all `__init__` methods
- Add type annotations to all parameters

### Action 2: Fix `health/status.py` (29 errors)

Errors are `[attr-defined]` - accessing `_data` and `_data_lock` on singleton:
- This appears to be a singleton pattern issue with class attributes
- Need to review the singleton implementation

### Action 3: Fix `config/loader.py` (30 errors)

Likely type issues with config loading and validation.

---

## Execution Plan

Due to the high complexity, I will:
1. Start with `errors.py` (26 errors) - well-contained, easy to type
2. Then `health/status.py` (29 errors) - singleton pattern fix
3. Commit intermediate progress
4. Continue with remaining files

---

## Notes

- Some errors may be interdependent (fixing one file may reduce errors in others)
- Consider adding `# type: ignore` for third-party library issues
- May need to update mypy config for some edge cases
