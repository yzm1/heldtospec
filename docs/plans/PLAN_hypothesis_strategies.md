# Plan: Hypothesis Strategies for DataFrames & Configs (21.2.3, 21.2.4)

## Objective
Introduce reusable Hypothesis strategies for generating test DataFrames and valid configuration dictionaries to support property-based testing across metrics and CLI flows.

## Scope
- Add composable Hypothesis strategies to tests/conftest.py.
- Provide strategies for common column types (int, float, string, bool, datetime).
- Provide a valid config strategy aligned with current schema defaults.

## Non-Goals
- Adding new property tests (tracked in 21.2.5+).
- Updating CI or test settings.

## Proposed Strategy API
- `st_columns_*`: Column strategies for each dtype.
- `st_dataframe_*`: DataFrame strategies with bounded size.
- `st_valid_config`: Minimal valid config dictionaries.

## Implementation Steps
1. Add Hypothesis imports in tests/conftest.py (guarded by test context).
2. Implement column strategies with bounded ranges and optional nulls.
3. Implement DataFrame strategy using composite builder to map column -> values.
4. Implement valid config strategy that references stable filenames and minimal tasks.
5. Document intended usage in docstrings.

## Risks & Mitigations
- **Flaky tests**: Keep ranges and sizes constrained.
- **Slow generation**: Prefer simple strategies and short lists.
- **Schema drift**: Base config strategy on existing fixtures and config defaults.

## Validation
- Ensure test collection succeeds with Hypothesis installed.
- No existing tests should fail due to new strategies.

## Follow-ups
- 21.2.5+ property tests can reuse these strategies.
