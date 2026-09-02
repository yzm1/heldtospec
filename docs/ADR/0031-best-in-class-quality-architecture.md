# ADR-0031: Best-in-Class Quality Architecture

**Status**: Accepted
**Date**: 2026-08-24
**Deciders**: HeldToSpec maintainers

## Context

At the time this decision was adopted, HeldToSpec had a capable Polars-native
execution core, broad format and metric coverage, and a large test suite, but
its quality mechanisms had grown feature by feature. Runtime results were
represented by `RunResult`, the public `api.ValidationResult`, the unrelated
configuration diagnostic now named `ConfigValidationReport`, and local CLI
wrappers. CI ran many tests but did not yet prove that documentation,
artifacts, extensions, security, typing, and performance formed one releasable
system.

A best-in-class data-quality engine needs one trustworthy answer that can flow
unchanged into automation. Quality must be an architectural property and a
release invariant, not a collection of optional checks.

## Decision

We adopt the lifecycle and gates in
[the HeldToSpec Quality Standard](../QUALITY_STANDARD.md).

### 1. One runtime result boundary

`heldtospec.ValidationResult` is the canonical public result. Execution-domain
objects are converted exactly once, after all tasks reach a terminal state.
CLI formatters, configured outputs, history persistence, hooks, notebooks, and
library callers consume this object. Anonymous or duck-typed result wrappers
are not permitted.

Configuration diagnostics use a distinct `ConfigValidationReport` name. The
word `ValidationResult` means a data-validation run at public boundaries.

### 2. Plan before execution

Resolved configuration is semantically validated into an immutable plan. The
plan resolves sources, scopes, metrics, parameters, columns, outputs, plugin
versions, and resource policy before data computation. Execution never mutates
the caller's `RootConfig` and never discovers a typo halfway through a run.

### 3. Explicit metric input shapes

Metric invocation shape is registry metadata, not an evaluator guess. A metric
declares `column`, `slice`, or `predictor_target` input independently of the
capabilities a scope provides. Planning rejects incompatible pairings. In a
column-iterating scope, slice metrics execute once per yielded slice while
column metrics execute once per selected column; aggregate metrics are never
duplicated merely because a scope can also iterate columns.

### 4. Fail closed, report precisely

Unknown or unexecuted work is not success. Errors, skips, violations,
cancellation, timeouts, partial results, and action failures are separate
machine-readable states with deterministic exit precedence. Degradation may
continue independent work but cannot erase the original failure.

### 5. Pure core, effectful edge

Loading and metric evaluation produce records. History, notifications, files,
and remote outputs run afterward as actions over the canonical result. Each
action has its own outcome and retry policy. An action cannot mutate metric
truth, while a failed required action can affect the process exit policy.

### 6. Mechanically enforced quality

The Quality Standard's gates are release blockers. CI verifies the source,
documentation, public boundary, extension packages, and built artifacts.
Performance checks require a baseline and understand whether lower or higher is
better. Security defaults are safe without requiring users to discover a flag.

## Consequences

- Result/output/history code becomes simpler and type-checkable, at the cost of
  a deliberate migration from overlapping internal result shapes.
- Semantic validation does more work before execution but prevents expensive
  partial runs caused by configuration mistakes.
- Existing tests that skip difficult product paths must become real tests or be
  removed with the unsupported behavior.
- Releases remain blocked while a required gate is red; thresholds cannot be
  relaxed merely to make a release pass.
- Plugin authors gain a smaller, versioned contract and executable scaffold.

## Alternatives rejected

- **Keep structural typing for outputs.** It made local wrappers convenient but
  allowed silent contract drift and gave static analysis nothing dependable to
  prove.
- **Treat CI checks as advisory.** Advisory coverage, security, and performance
  checks permit regressions precisely where tests are weakest.
- **Build a hosted control plane first.** HeldToSpec can match the operational
  correctness of larger platforms while preserving its local-first advantage;
  a service is not required to make the engine trustworthy.
