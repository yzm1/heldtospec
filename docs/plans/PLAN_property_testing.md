# Plan: Property-Based Testing Research & Strategy (21.2.1, 21.2.2)

## Objective
Establish best-practice guidance for property-based testing in Quivra, focusing on data validation invariants, Hypothesis strategies, and shrink-friendly assertions. Produce an ADR outlining the testing strategy to inform future test development.

## Scope
- Research and summarize property-based testing best practices relevant to data validation.
- Define recommended invariants for core metric classes (null-handling, numeric, string, temporal).
- Outline Hypothesis strategy guidelines (dataframes, schemas, configs).
- Specify shrink-friendly assertion patterns and failure reporting.
- Document strategy in an ADR (docs/ADR/0030-property-testing.md).

## Non-Goals
- Implement Hypothesis strategies or tests (tracked in 21.2.3+).
- Modify CI configuration.

## Inputs & References
- Hypothesis documentation (general guidance).
- Existing metrics and validation patterns in src/metrics/* and tests/.
- Current test harness and fixtures.

## Deliverables
- ADR: docs/ADR/0030-property-testing.md
- Tracker status updates for 21.2.1 and 21.2.2

## Implementation Steps
1. Draft ADR structure: context, decision, rationale, invariants, strategy guidance.
2. Capture invariants per metric category with examples of properties.
3. Define generator guidelines (size caps, dtype coverage, null rates, string length bounds).
4. Add shrinking recommendations (avoid overly complex assertions; prefer monotonic properties).
5. Document execution constraints (health checks, max examples, deadlines).
6. Update tracker statuses to completed after ADR is added.

## Risks & Mitigations
- **Overly broad invariants** → Keep invariants minimal and measurable.
- **Strategy complexity** → Prefer composable, reusable strategies with clear boundaries.
- **Flaky tests** → Recommend bounded sizes and deterministic settings.

## Validation
- ADR content reviewed for completeness and actionable guidance.

## Follow-ups
- 21.2.3: Implement Hypothesis strategies in tests/conftest.py.
- 21.2.5+: Add property tests by metric class.
