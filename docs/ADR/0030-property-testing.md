# ADR 0030: property-based testing strategy

**Status**: Accepted  
**Date**: 2026-01-20  
**Deciders**: maintainer  
**Technical Story**: Establish property-based testing guidance for data validation metrics

## Context

HeldToSpec relies on deterministic unit tests for metrics and configuration validation. These tests cover known cases but miss edge conditions (null distributions, extreme numeric values, unusual strings, or mixed dtypes). A property-based testing strategy is needed to systematically explore edge cases while keeping tests stable and maintainable.

## Decision

We will adopt **Hypothesis-based property testing** with curated, bounded strategies and a small, stable set of invariants. The approach prioritizes shrink-friendly assertions, predictable runtime, and clear diagnostics when failures occur.

### Strategy guidelines

1. **Bounded DataFrames**
   - Limit rows and columns to modest sizes (e.g., 1–200 rows, 1–20 columns).
   - Cap string lengths and numeric ranges to reduce flakiness.
   - Explicitly include `None`, `NaN`, and `Inf` variants in numeric strategies where supported.

2. **Typed Column Strategies**
   - Provide separate strategies for numeric, string, boolean, and temporal columns.
   - Keep type purity within a column unless testing mixed-type behavior explicitly.

3. **Config Strategies**
   - Generate minimal valid configs aligned with existing schema defaults.
   - Prefer small, composable config fragments over fully randomized large configs.

4. **Shrink-Friendly Assertions**
   - Use monotonic or bounded invariants rather than precise equality when possible.
   - Prefer assertions that stay valid as data shrinks (e.g., "metric output is non-negative").

### Core invariants (baseline set)

- **Null Safety**: Metrics should not crash with nulls anywhere in the input.
- **Type Stability**: Metric outputs must match declared result types.
- **Non-Negativity**: Count-like metrics are never negative.
- **Range Bounds**: Percentages stay between 0 and 100 and ratios between 0 and 1, inclusive.
- **Min/Max Coherence**: If both exist, `min <= max`.
- **Stddev Bounds**: Standard deviation is never negative.
- **Uniqueness Bounds**: Unique counts never exceed row counts.

### Hypothesis settings

- Use conservative defaults in CI (e.g., `max_examples=50`, `deadline=None`).
- Suppress known slow health checks when necessary, but keep to a minimum.
- Prefer explicit seeds only when debugging a specific failure.

## Consequences

### Positive
- **Higher coverage** of edge cases without manual enumeration.
- **Regression detection** for subtle failures with nulls, NaN, or extreme values.
- **Documentation** of expected invariants for each metric category.

### Negative
- **Increased test runtime** if bounds are not kept tight.
- **Potential flakiness** if strategies are too broad or assertions too strict.

## Alternatives considered

1. **Example-only testing**
   - Pros: Simple and fast
   - Cons: Misses edge cases and combinatorial behaviors

2. **Custom fuzzing without Hypothesis**
   - Pros: Full control over generation
   - Cons: No shrinking or built-in diagnostics; higher maintenance cost

3. **Large randomized integration tests**
   - Pros: Realistic distributions
   - Cons: Slow and difficult to debug; noisy failures

## Implementation notes

- Strategies live in tests/conftest.py to maximize reuse.
- Property tests live in tests/property/ and target one invariant per test.
- Keep property tests deterministic under CI settings.

## Related work

- [ADR 0026: Parallel Execution](0026-parallel-execution.md)
- [docs/TEST_DATA.md](../TEST_DATA.md)
