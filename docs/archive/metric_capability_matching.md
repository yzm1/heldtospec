# Plan: Metric Capability Matching

## Objective
Implement and centralize metric capability validation to ensure that metrics are only applied to view strategies that support their requirements (e.g., a metric requiring a full column shouldn't run on a row-by-row slice). This addresses tasks 3.5.2 and 3.5.3.

## Tasks

### 1. Refactor Validation Logic
- Move `_validate_metric_capabilities` from `src/quivra/cli.py` to `src/quivra/validator.py`.
- Rename it to `validate_metric_capabilities`.
- Ensure it accepts `AnalysisTask` and `strategy_capabilities` (Set[ViewCapability]).
- Ensure it raises `ConfigError` on failure.

### 2. Update CLI
- Update `src/quivra/cli.py` to import `validate_metric_capabilities` from `validator.py`.
- Replace the local function call with the imported one.

### 3. Testing
- Create `tests/unit/test_capability_matching.py`.
- Test cases:
    - **Valid Match**: Metric requires `ITERATES_OVER_COLUMNS`, Strategy provides it.
    - **Invalid Match**: Metric requires `PROVIDES_FULL_DATASOURCE`, Strategy only provides `ITERATES_OVER_COLUMNS`.
    - **No Requirements**: Metric has no requirements (should pass).
    - **Multiple Requirements**: Metric requires A and B, Strategy provides A and B.
    - **Partial Match**: Metric requires A and B, Strategy provides only A (should fail).
    - **Parameterized Metrics**: Ensure validation works for parameterized metrics too.

## Dependencies
- `src/quivra/validator.py`
- `src/quivra/cli.py`
- `src/quivra/registry.py`
- `src/quivra/capabilities.py`
