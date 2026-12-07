# HeldToSpec quality standard

This document is normative. Passing happy-path tests alone does not make a
HeldToSpec release ready; it must satisfy every gate below from a clean
checkout. The architecture behind these gates is pinned by
[ADR-0031](ADR/0031-best-in-class-quality-architecture.md).

## Product standard

HeldToSpec must make data-quality decisions that are reproducible, explainable,
safe to automate, and inexpensive to operate. In practical terms:

- the same config, inputs, plugin set, and seed produce the same ordered result;
- invalid or incomplete work never reports success;
- every result says what ran, on which slice, what it observed, whether it
  passed, how long it took, and why it failed or was skipped;
- library, CLI, history, hooks, and output plugins observe the same result
  contract;
- secrets are redacted by default and external effects happen only after a
  complete result exists;
- lazy and streaming execution preserve semantics, not just performance;
- metric input shape is explicit, planned before execution, and never inferred
  from a metric name;
- configuration, CLI, plugin, output, and exit-code compatibility are explicit
  and mechanically checked.

The competitive bar is broader than a metric catalogue. [Great
Expectations](https://docs.greatexpectations.io/docs/core/trigger_actions_based_on_results/)
couples reusable validations to result-driven actions; [Soda](https://docs.soda.io/)
unifies contracts, testing, and historical observability; and
[Pandera](https://pandera.readthedocs.io/en/stable/) emphasizes expressive,
backend-aware validation with lazy execution. HeldToSpec's differentiator is to
deliver those operational qualities in a compact, local-first, Polars-native
engine without requiring a hosted control plane.

## Canonical lifecycle

```text
config sources
     │
     ▼
resolve → schema-validate → semantic-validate → immutable execution plan
                                                     │
                                                     ▼
                                      load → slice → evaluate → aggregate
                                                     │
                                                     ▼
                                            ValidationResult
                                             │      │      │
                                             ▼      ▼      ▼
                                          outputs history hooks
```

Resolution, validation, planning, execution, and actions are separate phases.
No phase may silently discard an unknown field, source, scope, metric, output,
or validator. Output failures are recorded as action failures without rewriting
the already-computed data-quality result.

## Required contracts

### Runtime result

`heldtospec.ValidationResult` is the only public runtime result contract. It owns:

- overall status and semantic exit code;
- ordered metric records;
- threshold violations;
- task and action outcomes;
- resolved config identity and run metadata;
- JSON-safe serialization with an explicit schema version.

`RunResult` and `TaskResult` may remain execution-domain objects, but conversion
to `ValidationResult` occurs once. CLI rendering, history, hooks, and output
plugins consume that same instance. Local duck-typed wrappers are forbidden.

Configuration validation returns a separately named diagnostic report. It must
never be confused with a completed data-validation run.

### Metric record

Every metric record has stable required keys: task, dataset, metric, scope,
column, slice identity, value, status, `duration_ms`, details, error, and metric/plugin
identity. Slice metadata cannot overwrite those reserved keys. Non-finite and
extension-provided values must serialize to standards-compliant JSON.

### Status and exit semantics

The status lattice is deterministic:

1. cancellation or timeout;
2. configuration/plugin failure;
3. data or metric execution failure;
4. partial execution;
5. threshold violation;
6. success.

A run with zero executed checks succeeds only when the caller requests
configuration-only validation. Skips carry a machine-readable reason.

### Extensions

The six entry-point groups (`metrics`, `outputs`, `ingest`, `loaders`, `hooks`,
and `scopes`) share one compatibility handshake. Discovery is deterministic,
duplicate names fail unless an explicit override policy is selected, and the
generated plugin project is an executable contract test for the public API.

## Release gates

All gates are blocking unless the table explicitly calls them scheduled.

| Dimension | Required evidence |
|---|---|
| Correctness | Full unit, property, integration, end-to-end, and example suite passes with no unconditional debt skips, collection warnings, or order dependence. |
| Static correctness | Ruff check and format pass for shipped Python and tests; mypy reports zero errors for `src/heldtospec`; no source module exceeds 900 lines, no function exceeds 180 lines, and no function contains more than 35 structural branch nodes; no broad error baseline or incomplete-module exclusion. |
| Coverage | At least 90% line and 85% branch coverage for core runtime modules, 80% overall, and 95% changed-line coverage. Critical CLI/result/output/security paths have direct tests regardless of aggregate percentage. |
| Compatibility | Config JSON Schema, CLI inventory, exit codes, documented imports, plugin scaffold, and `boundver` boundary lock all match the implementation. |
| Packaging | Wheel and sdist build reproducibly, pass metadata checks, contain no caches/internal notes, install in a clean environment, and smoke-test on every supported Python version. Satellite packages run their own tests and artifact smoke checks. |
| Documentation | Strict MkDocs build passes; every shipped YAML example loads and passes semantic checks; standalone CLI commands parse; runnable Python tutorials execute; illustrative Python fragments compile and documented imports resolve; generated inventories match their registries; the prose gate reviews every public documentation surface and blocks new project-style violations. |
| Security | Strict dependency audits cover core and every satellite base graph plus each shipped `all` runtime-extra graph on every supported Python; CodeQL passes; Gitleaks scans the complete reachable Git history with only exact reviewed-fingerprint exceptions; secrets are redacted by default; hostile names/values are tested at every renderer; release artifacts include provenance and a reproducible SBOM of the candidate's resolved runtime closure, excluding installer and generator tooling. |
| Performance | CI compares the base and proposed commits on the same runner and dependency environment, using median wall time and peak RSS with metric-specific directionality; missing measurements fail rather than skip. The committed machine-readable snapshot remains a complete local reference and contract check, not a cross-machine CI comparator. A versioned manifest assigns every focused and extended benchmark to blocking PR, nightly, connector, soak, or manual external automation. Scheduled runs validate warm-state behavior, outputs/history/hooks, controls, scale exponents, cardinality/skew, join stress, wide schemas, small files, concurrency, difficult data, local connectors, streaming memory bounds, and long-duration leak behavior. Versioned histories retain 30 successful-run comparisons in 90-day artifacts; scheduled regressions open a deduplicated issue and recoveries close it. |
| Reliability | Cancellation, timeout, retry, degradation, output failure, cleanup, and signal paths have deterministic integration tests. Every start notification has exactly one terminal notification. |
| Release | Version, changelog, schema version, API boundary, artifacts, and release notes agree; the installed artifact—not the source tree—passes the smoke suite. |

The core coverage aggregate is deliberately finite and reviewable. It consists
of `actions.py`, `api.py`, `evaluator.py`, `planning.py`,
`pipeline_executor.py`, and `results.py`; `tools/check_coverage.py` is the
machine-readable source of truth for that list. Adding or removing a module is
an architecture change, not a way to make the percentage move.

The prose gate covers every Markdown document in the repository root,
`.github/`, `docs/`, `examples/`, `packages/`, `benchmarks/`, `completions/`,
`src/`, and `tests/`, plus `docs/llms.txt`. Vale runs the Google developer
documentation package at a pinned release and the project rules for naming,
sentence-case headings, active voice, and avoidable filler. CI reports every
finding and blocks errors on added lines, so the existing corpus forms a
ratcheted baseline. The separate prose report ranks long sentences, possible
passive constructions, and abstract nouns for human review; those heuristic
counts do not determine pass or fail.

## CI topology

- **Every pull request and push to `main`:** Linux lint/format, typing, docs,
  schema/API compatibility, the test matrix, coverage, reproducible core and
  satellite builds, installed-artifact smoke tests on every supported Python,
  strict dependency and full-history secret scans, and the small performance
  regression suite. The test matrix covers every supported Python on pushes to
  `main` and, once the repository is public, on pull requests; while it is
  private, a pull request tests the oldest and newest supported Python.
  Windows/macOS endpoint coverage runs for public repositories and on manual
  dispatch.
- **Nightly:** the warning-clean suite with all optional connectors, expanded
  property campaigns, a large streaming-memory regression run, comprehensive
  scale/stress/difficult-data families, and local SQLite, DuckDB, and streaming
  JSON connector benchmarks. A scheduled run does this work only when the
  repository is public and `main` has a new commit; a manual dispatch always
  runs it. Reports are compared with the newest run that passed its own gate,
  and scheduled regressions create a GitHub issue.
- **Weekly/manual performance:** a 15-minute leak soak runs weekly under the
  same rule as the nightly; PostgreSQL and S3-compatible benchmarks run
  manually against repository-configured test systems. Soak failures create an
  issue and automatically resolve it after recovery.
- **Release:** build once, verify and sign those exact artifacts, generate a
  candidate-runtime-only SBOM and provenance, then publish the already-verified
  files.

## Runner budget

A private repository pays for every hosted-runner minute, so the workflows
are held to a budget that `tests/unit/test_workflows_stay_within_their_minutes.py`
enforces: every job has a timeout of at most 90 minutes, Windows and macOS
runners wait for a public repository, no workflow is triggered by another,
scheduled work waits for a public repository and a changed `main`, a newer
push cancels the CI run it supersedes, every artifact expires, and
Dependabot opens pull requests monthly.

## Change discipline

Every behavior change adds a failing reproduction first, updates the relevant
contract or ADR, and proves the installed-package path. A test may be skipped
only for a detected unavailable external capability, never because the product
path is difficult to exercise. A known defect belongs in an issue tracker; user
documentation describes the implemented behavior after the defect is fixed.
