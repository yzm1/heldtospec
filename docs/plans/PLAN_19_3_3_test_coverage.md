# Plan: 19.3.3 Increase Test Coverage to 85%+

## Goal
Raise overall test coverage from ~78% to at least 85% while keeping tests stable and meaningful.

## Constraints
- Keep changes production-quality and focused on gaps.
- Prefer unit tests over slow integration tests when possible.
- Avoid modifying public APIs unless required for testability.

## Approach
1. **Baseline coverage**
   - Run pytest with coverage to identify missing lines and modules with lowest coverage.
2. **Target low-coverage modules**
   - Prioritize utility modules and pure functions with minimal dependencies.
   - Add tests for error paths and edge cases.
3. **Stabilize tests**
   - Fix any test collection/import issues that block coverage runs.
4. **Validate**
   - Re-run coverage and confirm target >= 85%.

## Candidate Areas
- Pure functions in `src/quivra/` utilities and formatters.
- Validation/conversion helpers in `src/quivra/validation/`.
- CLI formatting utilities with deterministic outputs.

## Deliverables
- New/updated unit tests covering missing lines.
- Updated coverage report meeting 85%+.
- Tracker status updated to completed.
