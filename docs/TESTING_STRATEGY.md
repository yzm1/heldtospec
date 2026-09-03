# Testing strategy

What each kind of test covers here, which cells are empty, and the order to
fill them. Counts were measured on the working tree, not estimated; a file
matching two rows is counted in both.

The published version of this map is at
<https://claude.ai/code/artifact/3ce81ef2-37d2-4914-a39f-28005efac0b6>. This
file is the copy of record — if the two disagree, this one is right.

## Why axes rather than a total

A test count says nothing about whether a failure would be noticed.
`redaction.py` had every line covered and 36 of 49 mutants survived. The useful
question is which combinations of scope x generation x oracle exist, and which
are empty.

## Scope

| Layer | Files | State | Holds |
|---|---|---|---|
| Unit | 319 | strong | Metrics, config models, registry, errors |
| Component | 65 | strong | `metrics/`, `diff/`, `infer/`, `lineage/`, `profile/`, `generate/` |
| Integration | 57 | strong | Pipeline, outputs, streaming, parallel |
| Contract | 13 | good | Plugin entry points, envelope `schema_version`, boundver slices |
| System / E2E | 5 | thin but complete | 42 tests; all 13 subcommands covered |
| Acceptance | — | implicit | README quickstart and doc examples are executed; no BDD layer, and none needed |

## Generation

The weakest axis. Everything is hand-written or table-driven, and until this
week nothing generated sequences.

| Technique | Files | State | Fit |
|---|---|---|---|
| Example-based | ~4,000 | strong | Regressions and documented behaviour |
| Table-driven | 182 | strong | `parametrize` over metrics, formats, scopes |
| Property-based | 7 | growing | Registry-driven sweeps: row order, offset, nulls, NaN, purity, entry-point agreement |
| Fuzzing | 1 | absent in practice | YAML config and nine loaders are parser surfaces |
| Grammar-based | 0 | would help | Valid-ish configs reach planner and validator paths random bytes never will |
| Model-based / state-machine | 1 | started | `BaselineStore` sequences; the history DB and schema cache are next |

## Oracles

| Oracle | Files | State | Applies to |
|---|---|---|---|
| Exact output | most | strong | Metric values, error messages, exit codes |
| Invariant | 9 | good | No silent NaN; a metric is pure; nulls handled |
| Differential | 2 | good | parallel/serial, streaming/in-memory, batched/unbatched, CLI/library |
| Metamorphic | 9 | two relations only | Row order and constant offset; scaling and duplication unclaimed |
| Round-trip | 17 | good | Config load/dump, GX migration, envelope serialisation |
| Snapshot / golden | 4 | deliberately small | Plugin template copies, completion scripts |
| Characterization | 0 | correctly absent | For legacy code nobody understands; not this codebase |

## Purpose

| Kind | Files | State | Notes |
|---|---|---|---|
| Regression | many | strong | Most docstrings name the defect they came from |
| Smoke | — | in CI | Wheel installs, console script runs, quickstart exits 0 |
| Fault injection | 184 | strong | Timeouts, cancellation, unreadable sources, HTML-for-data |
| Performance | 21 | good | Two commits on one runner, not a portable budget |
| Soak | 2 | scheduled | Nightly streaming-memory workflow |
| Scalability | 1 | exists | `check_scaling.py` with declared rules |
| Recovery | 0 | narrow relevance | A run is a process; interrupt-mid-run is covered under cancellation |
| Security | — | gated | bandit, CodeQL, pip-audit, SBOM, redaction sweeps |
| Mutation | 1 module | proven, then stopped | `redaction.py` only: 45/47 killed, three real defects found |

## Environment

- **Python** 3.12 for the main suite; 3.10-3.14 for the three satellite wheels.
- **OS** Linux only. Windows and macOS jobs exist and are deferred until the
  repository is public.
- **Parallel** `-n auto --dist loadfile`; loadfile is mandatory because the
  metric registry is process-global.
- **Artifacts** reproducibility verified by building twice and comparing after
  normalisation.

## Build order

Ranked by consequence times absence, not by uncovered code.

- [x] **1. Model-based store sequences.** `BaselineStore` save/load/list driven
      by random operation sequences against a dict model.
      `tests/property/test_the_baseline_store_matches_a_model.py`
- [ ] **2. Config fuzzing.** Malformed YAML into `RootConfig`. The oracle is
      conduct, not correctness: never a traceback, never a hang, always a
      documented exit code and a message naming the field.
- [ ] **3. Mutation beyond one module.** Extend past `redaction.py` to
      thresholds, evaluator and registry. Four of six targeted mutations on the
      threshold comparisons survived when this was first tried.
- [ ] **4. Metamorphic: scaling.** Multiplying a column by k scales location
      metrics by k, spread by |k|, and leaves ratios untouched.
- [ ] **5. Metamorphic: duplication.** Duplicating every row leaves ratio
      metrics unchanged and doubles counts. Catches a wrong denominator.
- [ ] **6. Grammar-based config generation.** Generated *valid* configs reach
      the planner, scope resolver and threshold engine.
- [ ] **7. State machines for the remaining stateful surfaces.** The history DB
      (`--store-results`, `--compare-to-baseline`) and the schema cache.

## Deliberately absent

So a later reader does not mistake a decision for an oversight.

| Technique | Why not |
|---|---|
| Chaos / Jepsen | No distributed component; a run is one process reading files |
| Linearizability | Nothing concurrent is externally observable; parallel/serial equivalence is already tested |
| Load / spike | Not a service. Throughput is benchmarked, memory is soaked |
| Characterization | For code nobody understands; every module here records its intent |
| Visual / accessibility | No UI beyond terminal output, which is asserted directly |
