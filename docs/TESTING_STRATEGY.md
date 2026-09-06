# Testing strategy

Which techniques earn their place here, ranked by the failure modes observed
in this project rather than by a taxonomy.

The published copy of this map is at
<https://claude.ai/code/artifact/3ce81ef2-37d2-4914-a39f-28005efac0b6>. This
file is the copy of record; if the two disagree, this one is right.

## How this was derived, and how the first version was wrong

The first version of this document mapped a testing taxonomy onto the project:
here is what a fuzz test is, here is where one could go. It would have read
almost identically for any Python data tool, and it mis-ranked its own
priorities. Config fuzzing was second on the grounds that parsers are
classically fruitful. Twenty-five malformed configs -- empty, binary, wrong
root type, tab-indented, unclosed bracket, 100k-character scalar, path
traversal, self-referential `extends` -- produced twenty-five clean documented
exits and no traceback, no hang. The technique is sound and this is not where
it pays.

This version runs the other way. Most test docstrings here name the defect they
came from, which makes the repository its own defect record. Counting the
classes named across all test files gives the distribution below, and the plan
follows from it.

## The failure modes this project has

Counts are files whose docstrings describe that class of defect. Keyword-
matched, so approximate -- the ranking is the signal, not the number.

| Failure mode | Files | What it looks like here | Technique that finds it |
|---|---|---|---|
| Silent wrong answer | 114 | A number computed wrongly and reported confidently; a metric that says a column is clean when it is not | Metamorphic and differential oracles; mutation |
| Two copies drifted | 64 | Checked-in completions against the generator; a doc against the code; the threshold verdict computed in three places | Derive-don't-duplicate guards |
| Order dependence | 44 | A metric whose answer moves when rows are reordered | Property sweep over the registry |
| Test passed anyway | 41 | A test asserting the bug it was written against; a boundary held only by a migration fixture | **Mutation testing. Nothing else detects this class** |
| Partial coverage of a set | 30 | `doctor` reporting 6 of 12 core dependencies; the HTML guard covering 12 of 25 extensions | Sweeps derived from the authoritative registry |
| Docs promise vs behaviour | 29 | A documented flag that does nothing; an example that cannot run | Executable documentation |
| Declared but unreachable | 29 | 22 of 37 exported exceptions never raised; a config `metadata:` block nothing reads; two report fields never populated | Reachability sweeps |
| Boundary semantics | 18 | Whether a value equal to `max` violates | Mutation on the comparison operators |
| Caching staleness | 16 | Five formats re-read a changed file and five do not | Differential across formats |
| Path resolution | 8 | The same config runnable from one directory and not another | Differential across entry points |

Two things follow. Mutation testing is first because it is the only technique
that addresses the fourth row at all, and because the fourth row is what makes
the other rows survivable -- a suite that would not notice is why a defect
lasts. Metamorphic relations are second because the first row is the largest
and the numeric core is where a wrong answer is least visible.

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
| Metamorphic | 12 | five relations | Row order, constant offset, scaling, duplication, and a join against a unique key |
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

## The map: every surface, and how it is held

`Reach` is the number of test files that import the surface directly. Low reach
is not automatically bad -- `batching` is exercised entirely through pipeline
equivalence tests -- but it says where a defect would have the fewest
independent witnesses.

### Deciding a verdict

This is the path that turns data into pass or fail. A wrong answer here is
invisible: the run completes, the table renders, the exit code is confident.

| Surface | Lines | Reach | What it decides | How it goes wrong silently | How to hold it |
|---|---|---|---|---|---|
| `validation/thresholds.py` | 383 | 22 | Whether a value violates | Boundary inclusivity; NaN treated as passing; column threshold vs global precedence | **Mutation on every comparison operator.** Boundary now pinned directly; four of six first-pass mutants survived |
| `evaluator.py` | 519 | 20 | Which metrics run over which slices | A slice evaluated with the wrong column set; a metric error folded into a value | Differential: parallel/serial, batched/unbatched (both exist). **Mutation next** |
| `pipeline_executor.py` | 704 | 6 | The `ValidationResult` handed to hooks and outputs | Exit code diverging from the runner's; partial results counted as complete | CLI/library differential (added). **No module docstring: it does not state what it promises** |
| `cli/runner.py` | 8041 pkg | 101 | The process exit code | The third of three verdict computations, and the only one observable | Same differential; **collapse to one computation** is the real fix |
| `validator.py` | 714 | 14 | Whether a config is coherent before any data is read | A reference that resolves at plan time and not at run time | Round-trip against `--plan`; existing |

### Planning

| Surface | Lines | Reach | What it decides | How it goes wrong silently | How to hold it |
|---|---|---|---|---|---|
| `planning.py` | 774 | **4** | Name resolution, source binding, `plan_id` | A task planned against the wrong dataset; **two different configs sharing a `plan_id`** | Determinism is tested; **injectivity is not**. A collision makes two different plans indistinguishable to any cache or audit trail |
| `planning_bindings.py` | 165 | 11 | Whether a metric can bind to a scope and columns | A binding accepted that fails at run time | Was reach **0**; now named directly, 23/23 |
| `dag.py` | 327 | 8 | Dataset construction and joins | Join semantics: `left` behaving as `inner`, row multiplication on a non-unique key | Join types were already held with an exhaustiveness guard. The relation is now too: `test_a_join_does_not_change_what_the_left_table_says.py`. **A repeated right key multiplies rows with no signal at all** -- open decision below |

### Data in

| Surface | Lines | Reach | What it decides | How it goes wrong silently | How to hold it |
|---|---|---|---|---|---|
| `ingest/` | 3,419 | 51 | Bytes to a frame, across 25 extensions | A format that parses and yields different types; **caching staleness differing by format** | **Cross-format equivalence**: the same logical table in every supported format must give identical metric values |
| `schema_cache.py` | — | 5 | Whether a schema is re-read | Five formats re-read a changed file and five do not | Differential across formats; the split is recorded as a decision |
| `document.py` | 316 | 2 | JSON/YAML/TOML path validation | A path expression matching the wrong node | Round-trip and metamorphic on path shape |

### Data out

| Surface | Lines | Reach | What it decides | How it goes wrong silently | How to hold it |
|---|---|---|---|---|---|
| `output/` | 2,629 | 28 | What a consumer reads | The same value rendered differently per format; a number rounded in one path only | **Cross-output equivalence**: one result to csv, json, parquet must carry identical numbers |
| `validation/converter.py` | — | 22 | The report shape | Reading a column that does not exist and defaulting silently -- this happened, twice | Field-by-field assertion against a real run |
| `diff/`, `lineage/`, `profile/` | 1,280 | 18 | Secondary reports | Determinism; a summary that disagrees with its own detail | Existing determinism tests; internal-consistency properties |

### State that outlives a run

| Surface | Lines | Reach | What it decides | How it goes wrong silently | How to hold it |
|---|---|---|---|---|---|
| `anomaly/` | 633 | 9 | Baselines and anomaly verdicts | Identity collision; overwrite ordering; a corrupt file destroying a dataset's baselines | **Model-based sequences — done.** Corruption path exists and is undriven |
| `history/` | 247 | **2** | Stored runs, `--compare-to-baseline` | Same class as above, with a database | Model-based sequences; item 6 |

### Reliability primitives

Thinly reached, and each one is the thing that is supposed to work when
everything else is failing.

| Surface | Lines | Reach | How it goes wrong silently |
|---|---|---|---|
| `timeout/` | 254 | 2 | A deadline that never fires, or fires between slices only -- which happened |
| `cancellation/` | 188 | 5 | Ctrl-C acknowledged and the run continues |
| `retry/`, `resilience/` | — | 3, 2 | A retry that masks a permanent failure as transient |
| `ratelimit/` | 270 | 1 | A limiter that does not limit |
| `signal_safety.py` | — | 1 | Reentering a buffer from a signal handler |
| `redaction.py` | — | 2 | A secret reaching a log. **Reach of 2 is misleading: 45 of 47 mutants killed** |

### Extension surface

| Surface | Lines | Reach | How it goes wrong silently |
|---|---|---|---|
| `registry.py`, `metric_loader.py` | 1,055 | 62, 55 | A plugin silently shadowing a built-in; duplicate names resolved by import order |
| `metrics/` | 7,919 | 47 | The largest surface. A wrong number, reported confidently |
| `scopes/` | 1,678 | 22 | A slice built from the wrong rows or columns |
| `contracts/` | 902 | 8 | A contract that cannot express a closed schema -- open decision |

## Build order

Each item names the failure mode it targets and why the existing suite cannot
catch that mode today. Ranked by the size of the mode times the absence of any
technique for it.

- [x] **1. Model-based store sequences.** Targets *silent wrong answer* in
      stateful code. `BaselineStore` is keyed on a composite identity and
      driven by `watch learn` / `watch run` in operator order; its bugs live in
      sequences, which no single-call test enumerates. Teeth-checked by
      removing `column` from the identity key.
      `tests/property/test_the_baseline_store_matches_a_model.py`
- [ ] **2. Mutation on the numeric core.** Targets *test passed anyway* (41)
      and *boundary semantics* (18). Proven here: `redaction.py` went 13/49 to
      45/47 and surfaced three real defects, and a first pass at the threshold
      comparisons had four of six mutants survive. Scope is one module of
      roughly 250. Next targets in order: `validation/thresholds.py`,
      `evaluator.py`, `registry.py`. Not a test to write but a method to run;
      done means a recorded score and every survivor either killed or argued
      equivalent in `pyproject.toml`, as `redaction.py` already does.
- [x] **2a. Cross-format equivalence.** Targets *silent wrong answer* on the
      largest ingest surface. One logical table written to CSV, TSV, JSON,
      JSONL, Parquet, Arrow, IPC and Avro must give identical metric values and
      schema. Existing loader tests check each against its own expectation,
      which catches a loader that fails and not one that disagrees. Teeth-checked
      by casting the Parquet loader's columns to text: it parses fine and the
      answers move.
      `tests/property/test_every_format_reads_the_same_table.py`
- [x] **3a. Metamorphic: scaling.** Targets *silent wrong
      answer* (114) on the numeric core. Multiplying a column by k must scale
      location metrics by k, scale spread by |k| and leave ratios untouched;
      duplicating every row must leave ratios unchanged and double counts. The
      second catches a wrong denominator, which is how a percentage metric goes
      wrong without ever erroring. Subjects derived from the registry, and the
      classification of each metric predicted rather than measured -- measuring
      it would assert whatever the code does.
      `tests/property/test_scaling_a_column_moves_the_right_metrics.py`, 83
      core metrics triaged. Scoped to the core package after the sweep proved
      environment-dependent: installing `heldtospec-llm` adds metrics to the
      registry, so the same commit passed CI and failed for a contributor who
      had followed GETTING_STARTED.
- [x] **3b. Metamorphic: duplication.** The other half, and the sharper one:
      it is how a wrong denominator is caught.
      `tests/property/test_duplicating_every_row_moves_only_the_counts.py`,
      15 metrics classified and 20 excluded with a reason. Not the mirror of
      scaling, which is what made it worth writing:
      `column_uniqueness_percentage` *halves* (distinct values over a doubled
      total), and every sample-corrected moment moves, because `n-1` does not
      become `2(n-1)`. Two fixture decisions carry their own tests: the rows
      are repeated in place rather than the frame concatenated with itself,
      since concatenation also permutes; and the column carries a repeat, a
      null and a far outlier, because on five clean distinct values three of
      the counts are zero and "doubles" is satisfied by `2 * 0 == 0`.
- [x] **3c. Metamorphic: a join preserves the left table's answers.** Done
      alongside, because a fan-out join is the way row duplication actually
      reaches a user.
- [~] **4. Reachability sweeps.** Targets *declared but unreachable* (29).
      Exceptions and exit codes are both swept
      (`test_public_exceptions_are_reachable.py`,
      `test_documented_exit_codes_are_reachable.py`). Config fields are now
      asked of the *output* rather than of the source, because a name-based
      sweep cannot do this job -- `.name` and `.version` occur throughout
      `src/` for unrelated reasons and would return a confident false negative
      on exactly the fields that turned out to be unreachable. See the open
      decision below. Still to do: capabilities no scope provides.
- [x] **5. Remaining hand-written lists.** Targets *partial coverage of a set*
      (30), a mode this project has repeated at least four times. Find lists
      that mirror something derivable and derive them. `doctor` and the remote
      HTML guard were two; the audit found the rest by parsing every
      module-level literal collection in `tests/` and reporting those that are
      a *proper subset* of a derivable set -- the registry, the loader
      extensions, the output types, the scopes, the exit codes. Eighteen hits,
      most of them legitimate classifications that already carry an
      exhaustiveness guard. Three were not:
      - `test_sql_identifiers_are_validated.py` named three modules; now
        discovers every module that splices into a SQL string. **Done.**
      - `test_no_metric_contacts_the_network.py` verified a product-level
        privacy claim for 3 metrics of 86, chosen because their *names*
        suggested a remote call -- the one property a metric that phones home
        is least likely to have. Now sweeps 47. **Done.**
      - `test_large_file_loaders_stay_lazy.py` classified 8 extensions of 25;
        four of the unexamined seventeen turned out to be lazy while the
        documented list said nothing. Now exhaustive in four categories.
        **Done.**
      - `test_batching_is_answer_preserving.py` listed eight metrics while
        its own docstring said "the ten `can_batch` metrics" -- the drift
        written down in the same file. Now derived. **Done**, and it exposed
        an undocumented-by-test rule: putting a `column_metrics` block on the
        task carrying `checks:` *replaces* those checks for the matched
        columns, which cut that run from 40-odd records to 8.
        `test_a_column_rule_replaces_the_checks_for_that_column.py` now holds
        the rule `docs/CONFIG_REFERENCE.md` states in one clause.
      - `test_output_delivery_failure_policy.py` tested the `required`
        policy over four outputs, described in its own comment as "every
        bundled output that writes a file by `path`". It was not:
        `prometheus` and `stdout` write files too, and `prometheus` was the
        one bundled output for which `required: true` did nothing -- it logged
        the write failure and returned normally, so a monitoring file that was
        never written left the run at exit 0. Derived; **done**.
      Item 5 is complete. Three of the four lists it found were hiding a
      defect, which is the argument for the technique: a list that mirrors a
      derivable set is not a stylistic problem, it is where the untested cases
      accumulate.
- [x] **6. State machines for the other stateful surfaces.**
      - The history DB behind `--compare-to-baseline` now has a model:
        `tests/property/test_the_history_store_matches_a_model.py`. Its
        contract is four rules that interact -- most recent first, a limit,
        sampled runs excluded, and `column_name=None` meaning *no column*
        rather than *any column* -- and two example tests covered one
        interleaving each. The model is written from the contract rather than
        from the query, so if the two disagree it sides with the contract.
      - The schema cache turned out to be the one already covered: staleness,
        concurrent saves, leftover temp files and a corrupt entry each have a
        test, plus a cross-format sweep. Nothing to add, which is worth
        recording so the next reader does not re-derive it.
      - `BaselineStore`'s corruption recovery had no test at all -- nothing in
        the suite mentioned `.json.corrupt`. Both branches are now driven,
        including the one that refuses to overwrite a file it could not back
        up, which runs when the filesystem is already misbehaving and destroys
        data if it is wrong.
        `tests/unit/test_a_damaged_baseline_file_is_preserved.py`

Every numbered item is now done. What follows the checklist is the exit
criterion, which is a measurement rather than a list, and the two open
decisions recorded above.

**Exit criterion.** Checkboxes are not a finish line. The measurable one is a
mutation score on the modules that decide a verdict, with every survivor killed
or recorded as equivalent with its reason. `redaction.py` is the worked example
of what that looks like.

| Module | Before | Now | Survivors |
|---|---|---|---|
| `redaction.py` | 13/49 | 45/47 (95.7%) | 2, both argued in `pyproject.toml` |
| `metrics/basic_stats.py` | 103/128 (80.5%) | **126/128 (98.4%)** | 2, both argued in the test file |
| `validation/thresholds.py` | 42/51 (82.4%) | **50/51 (98.0%)** | 1, a log-only default string |
| `evaluator.py` | 20/31 (64.5%) | **27/29 (93.1%)** | 2, both argued |
| `cli/runner.py` | 59/77 (76.6%) | **70/77 (90.9%)** | 7: CLI-flag conjunctions and one argued-equivalent numeric guard |
| `ingest/remote_guard.py` | 23/29 (79.3%) | **29/29 (100%)** | none |
| `ingest/json_streaming.py` | 22/32 (68.8%) | **30/32 (93.8%)** | 2, both the same batch-flush bound, measured equivalent |
| `memory/utils.py` | 12/21 (57.1%) | **21/21 (100%)** | none |
| `ingest/utils.py` | 28/38 (73.7%) | **37/38 (97.4%)** | 1, a defensive check, measured equivalent |
| `pipeline_executor.py` | 52/85 (61.2%) | **84/85 (98.8%)** | 1, equivalent by the shape of the code |
| `validator.py` | 45/53 (84.9%) | **52/53 (98.1%)** | 1, measured equivalent over all 86 metrics |
| `scopes/strategies/base.py` | 24/27 (88.9%) | **27/27 (100%)** | none |
| `scopes/helpers.py` | 25/25 (100%) | **25/25 (100%)** | none, already held |
| `planning_bindings.py` | 18/23 (78.3%) | **23/23 (100%)** | none |
| `testing/assertions.py` | not measured | **19/20 (95.0%)** | 1, a short-circuit, argued equivalent |
| `testing/generators.py` | not measured | **34/37 (91.9%)** | 3, all argued equivalent in the test file |
| `testing/fixtures.py` | not measured | **37/38 (97.4%)** | 1, argued equivalent in the test file |
| `evaluation_results.py` | not measured | **10/10 (100%)** | none |
| `metrics/text_columns.py` | new module | **6/6 (100%)** | none |
| `profile/insights.py` | 20/25 (80.0%) | **25/25 (100%)** | none |
| `ingest/remote_guard.py` | 13/29 (44.8%) | **29/29 (100%)** | none |
| `migrate/gx/mappings.py` | 28/29 (96.6%) | **34/34 (100%)** | none |
| `metrics/validity/ranges.py` | 21/33 (63.6%) | **33/33 (100%)** | none |
| `scopes/strategies/grouped.py` | 6/6 (100%) | **6/6 (100%)** | none, already held |
| `scopes/strategies/sampled.py` | 9/12 (75.0%) | **12/12 (100%)** | none |
| `scopes/strategies/correlation.py` | 8/9 (88.9%) | **9/9 (100%)** | none |
| `scopes/strategies/slice.py` | 15/17 (88.2%) | **16/17 (94.1%)** | 1, argued equivalent in the test file |
| `scopes/strategies/windowed.py` | 10/11 (90.9%) | **10/11 (90.9%)** | 1, argued equivalent in the test file |
| `output/plugins.py` | 23/42 (54.8%) | **42/42 (100%)** | none |
| `contracts/clauses.py` | new module | **26/26 (100%)** | none |
| `contracts/prove/register.py` | new module | **21/22 (95.5%)** | 1, argued in the source: the branch is reached only when both states agree |
| `contracts/prove/odcs.py` | new module | **32/33 (97.0%)** | 1, argued in the source: no contract lists all 24 server types |
| `contracts/prove/witness.py` | 19/41 (46.3%) | **30/38 (78.9%)** | 8, all argued in the test file |
| `contracts/prove/operators.py` | 36/53 (67.9%) | **41/53 (77.4%)** | 12, all argued in the test file |
| `registry.py` | 48/61 (78.7%) | **59/61 (96.7%)** | 2, one line, equivalent by construction |
| `ingest/core.py` | 35/46 (76.1%) | **43/46 (93.5%)** | 3, all equivalent in effect |
| `timeout/context.py` | 18/19 (94.7%) | **19/19 (100%)** | none |
| `cancellation/token.py` | 8/8 (100%) | **8/8 (100%)** | none, already held |
| `ratelimit/bucket.py` | 18/24 (75.0%) | **24/24 (100%)** | none |
| `dag.py` | 22/24 (91.7%) | **24/24 (100%)** | none |
| `resilience.py` | 14/16 (87.5%) | **16/16 (100%)** | none |
| `metric_loader.py` | 23/32 (71.9%) | **25/32 (78.1%)** | 7, argued: 3 log-only, 3 strategy-not-contract, 1 unreachable |
| `planning.py` | 41/49 (83.7%) | **49/49 (100%)** | none |
| `anomaly/detectors.py` | 46/90 (51.1%) | **90/90 (100%)** | none |
| `anomaly/baseline.py` | 16/18 (88.9%) | **18/18 (100%)** | none |
| `anomaly/models.py` | 3/5 (60.0%) | **4/5 (80.0%)** | 1, equivalent: reached only where the value is already infinite |
| `metrics/stats.py` | 72/98 (73.5%) | **96/101 (95.0%)** | 5, all argued equivalent in the test file |
| `metrics/temporal.py` | 61/72 (84.7%) | **70/72 (97.2%)** | 2, one `elif` whose body is `pass` |
| `metrics/stability_checks.py` | 49/70 (70.0%) | **68/76 (89.5%)** | 8, all argued equivalent in the test file |
| `metrics/table_checks.py` | 17/20 (85.0%) | **20/20 (100%)** | none |
| `metrics/schema_checks.py` | 28/30 (93.3%) | **29/30 (96.7%)** | 1, unreachable behind an empty-schema refusal |
| `metrics/correlation.py` | 9/12 (75.0%) | **12/12 (100%)** | none |
| `metrics/string_checks.py` | 28/28 (100%) | 28/28 (100%) | none, already held |
| `metrics/consistency_checks.py` | 4/4 (100%) | 4/4 (100%) | none, already held |
| `metrics/completeness.py` | 4/4 (100%) | 4/4 (100%) | none, already held |
| `validation/builtin_validators.py` | 47/55 (85.5%) | **55/55 (100%)** | none |
| `validation/validators.py` | 26/28 (92.9%) | **28/28 (100%)** | none |
| `metrics/validity/*` (7 modules) | 114/120 (95.0%) | **119/120 (99.2%)** | 1, a guard that states its condition twice |
| `metrics/cross_table/*` (3 modules) | 105/126 (83.3%) | **120/126 (95.2%)** | 6, all argued equivalent in the test file |
| `metrics/network/source_validation.py` | 33/45 (73.3%) | **42/45 (93.3%)** | 3, redundant since the SSRF fix, monitored by an invariant |
| `evaluation_strategies.py` | 19/22 (86.4%) | **22/22 (100%)** | none |
| `errors.py` | 31/52 (59.6%) | **52/52 (100%)** | none |
| `output/slack.py`, `teams.py`, `email.py` | 69/107 (64.5%) | **107/107 (100%)** | measured together; siblings |
| `output/junit.py` | 21/21 (100%) | 21/21 (100%) | none, already held |
| `output/processing.py` | 10/15 (66.7%) | **15/15 (100%)** | none |
| `output/prometheus.py` | 16/18 (88.9%) | **18/18 (100%)** | none |
| `output/registry.py` | 11/15 (73.3%) | **15/15 (100%)** | none |
| `output/base.py` | 4/6 (66.7%) | **6/6 (100%)** | none |
| `output/s3.py` | 6/8 (75.0%) | **8/8 (100%)** | none |
| `api.py` | 41/48 (85.4%) | **46/48 (95.8%)** | 2, argued equivalent in the test file |
| `config/models.py` | 42/65 (64.6%) | **63/65 (96.9%)** | 2, both log-only debug indices |
| `resources.py` | 84/90 (93.3%) | **88/90 (97.8%)** | 2, one equivalent, one log-only |
| `validation/converter.py` | 13/26 (50.0%) | **26/26 (100%)** | none |
| `history/store.py` | 6/6 (100%) | 6/6 (100%) | none, and see the timeout note |

### The soundness package is measured but not finished

Five of its seven modules carry scores. Two do not, and the reason is cost
rather than oversight: `contracts/prove/grader.py` and `contracts/prove/dbt.py`
are reached only through tests that run 40s and 114s unmutated, and a per-mutant
`pytest` against those is hours for one module. They are recorded here as
**not measured** rather than left out of the table, because a module absent from
a coverage record reads as one that did not need covering.

The two generating modules -- `witness.py` and `operators.py` -- score lowest,
and that is the wrong way round. A wrong classifier gives a wrong answer about a
check; a wrong *generator* gives a confidently wrong answer about a check that
is fine, because the counterexample never violated anything and the check was
right to stay quiet. Both were raised by writing the invariant rather than more
cases: a counterexample must actually break its clause, verified by an oracle
written out independently of the operator that produced it.

Thirty survivors were left by the first pass. Eight were killed, and several
were real readings of a contract rather than arithmetic: `logicalType or
physicalType` becoming `and` records a type promise about nothing; the
`accepted` reader matching on *either* the property name or a dict value lets
any custom property silence a clause; `metric or rule` becoming `and` drops
every promise written in the deprecated spelling; and the canonicaliser's
scalar passthrough becoming `and` collapses `max: 100` and `max: "100"` to one
digest, so a verdict for the number would satisfy the gate for the string.

The remaining twenty-two are argued where they live -- twenty in the test
files, two in the source where the argument is a property of the code. The rule
applied: **a mutant is killed when it could make a counterexample stop
violating its clause, and argued when it cannot.** That distinction decides
whether a verdict is wrong; the rest is arithmetic that moves a number nobody
reads.

Run any of them with `python tools/mutate.py <module> <test paths…>`. Two
figures moved for reasons worth remembering: `evaluator.py` and
`basic_stats.py` both lost mutants when the driver stopped mutating string
literals and parameter markers, which are text and calling conventions rather
than logic; and `cli/runner.py` first read 63.6% because the slowest file in its
selection was dropped for runtime -- and that file was the one covering the
verdict clause.

`remote_guard.py` is the one module that reached 100%, and its shape is worth
naming: all six survivors were comparison operators, in a module whose entire
job is comparing. Two were the boundaries themselves -- a byte ceiling that
could have refused a file of exactly the configured size, and a stall deadline
that could have let a reply landing on the mark fall through to a read with no
deadline of its own. The other three were in the function that formats the
sizes the refusal quotes: covered on every line, asserted by nothing.

`json_streaming.py` is the case that pays for the whole method. Six of its ten
survivors sat inside one function, `stream_json_remote`, which is what a
cluster means: not ten weak assertions but an entry point no test called. It
returned an empty frame for every input -- `batch.append(obj)` and
`item_count += 1` are in the local streaming loader and were absent from the
remote one -- so a config with a remote JSON source produced a green verdict
over zero rows, and the dead `item_count` also switched off the guard that
turns a `cols:` typo into an error. Line coverage would not have found it: the
lines all ran. A cluster of survivors in one function is worth reading as a
map before it is read as a score.

`memory/utils.py` is the smallest entry and the clearest illustration of what
mutation adds to a passing test file. Seventeen tests were written first, they
all passed, and the score was 57.1% -- every survivor a unit conversion. The
assertions were relational (`total >= available`, percent within 0..100, "Low
memory" appears in the warning) and every one of them holds just as well if
the figures are bytes. Pinning the unit instead -- `total_mb` against psutil
directly, a refusal that has to read "1.0 TB needed" -- took it to 21/21. A
test that says a number is *consistent* is not a test that says it is *right*.

`ingest/utils.py` repeated the cluster lesson and added one. Six of its ten
survivors sat on the `or` chains of `analyze_protocol_error`, which is the
shape a list of alternatives makes when only one alternative is ever tested --
the existing tests sent one message per protocol, so every other spelling was
dead. Writing one case per disjunct, with the real SDK strings rather than
invented ones, showed that three of the commonest S3 failures matched no
branch at all: botocore renders the error *code* into the message, so
`NoSuchBucket` arrives unspaced and the branch written for "no such bucket"
never saw it. The added lesson is about where the strings come from. A hint
matched only by text the test made up is a hint that never fires in the
field, and it passes just as green.

`pipeline_executor.py` had the lowest baseline measured here, 61.2%, in the
module that decides the `ValidationResult` handed to hooks and to every
configured output. Thirteen of its thirty-three survivors sat in one function,
`_canonical_hook_result` -- the exit code a direct executor run reports, and
one of the three separate computations of "what did this run decide" that
ROADMAP wants collapsed into one. Every comparison in it was alive. The
precedence rules were the valuable part: a global error becomes DATA_ERROR
*unless* the run is already PARTIAL, and violations become
THRESHOLD_VIOLATION *unless* any record is an error. Both are `and`/`or`
swaps away from silently reporting the wrong kind of problem, and neither
changes anything a test looking only at "did it fail" would see. Finishing it took five more files and turned up
the same lesson repeatedly: every survivor was a *value nobody read* or a
*fallback nobody reached*. A task's duration and memory, the duration in a
hook payload, the planner's reason for a missing source, the message a hook
gets for a failure with no message -- each is produced on a path the tests
exercised and asserted by none of them.

The last survivor is equivalent by the shape of the code rather than by
sampling: the mutated clause is the left operand of `... or already_recorded`,
and every path reaching that handler has appended the task's result first, so
the expression is `X or True` whatever X is.

`validator.py` is the counter-example, and worth recording as one: it started
at 84.9% with no cluster, the highest baseline measured here. A well-held
module looks like that -- survivors scattered one to a check rather than
gathered in a function nobody called. Its eight were each a check that ran and
could not fail, the sharpest being `if not issues:` becoming `if issues:`,
which inverts *which* configs reach the planner: a clean config is never
plan-checked and a broken one is planned anyway. The configs that phase would
skip are exactly the ones that otherwise pass.

With this, every module in "Deciding a verdict" above has been measured.

`scopes/strategies/base.py` was measured next because of what it is rather
than what it scored: every one of the seventeen registered scopes inherits it,
so a fault there is not one metric answering wrongly but every metric in the
task answering about data the configuration did not describe. It started at
88.9%, and the survivor that mattered was
`task_config.scope_options or {}` -- `and` there yields `{}` for a task that
*has* options, silently dropping every `columns`, `exclude_columns`,
`group_by` and `column_range`, and a scope with no options is a legitimate
configuration so nothing errors.

Its last survivor is worth recording for a different reason: the test written
for it **passed and did not discriminate**. `pytest.raises(ConfigError,
match="column_range")` is satisfied by a *second* error further down the same
path, where the lookup cannot find the empty column name -- that message says
"column_range" too. Matching the guard's own sentence killed it. Mutation
grades the assertions, not only the code, and an over-broad `match=` is
exactly the "test passed anyway" shape aimed back at the test.

`output/plugins.py` was chosen by a convergence rather than by size. Sweeping
for short-probe substring assertions -- prompted by a test of mine that failed
on a coincidental "2.1" inside a timestamp -- put most of the weak ones in
output tests. Measuring the module they cover returned 54.8%, the lowest
baseline here after `pipeline_executor`. The weak assertions and the unheld
code were the same finding seen from two directions.

Its largest cluster was the `passed` column of the terminal table -- the
verdict a person reads when they run the tool by hand, while the exit code,
the envelope and the written artifacts stay correct because they are produced
elsewhere. `str(val).lower() == "false"` becoming `!=` renders every value
that is not the word "false" as **FAIL**: a green run shown red, in the only
place anyone is looking. The `.gz` suffix rule accounted for most of the rest,
written three times -- at the open, and in each of two success messages -- and
alive in all three copies.

`registry.py` was measured for the risk this document already named for it:
"a plugin silently shadowing a built-in; duplicate names resolved by import
order". The guard against that compares two registrations field by field and
treats a full match as a module reload. Six comparisons, every one alive --
flip a single `==` and a registration differing *only* in that field is filed
as a reload, so the warning never prints and a user's data is validated by
code they did not choose. One case per field is the only way a single flipped
comparison is visible, since a two-field difference is still caught by the
other five.

`ingest/core.py` is the path every run takes to turn bytes into a frame, and
its survivors were mostly about what the tool *says*. Both lines of the
file-not-found guidance were undefended -- including the one explaining that a
relative path resolves against the working directory rather than the config
file, which is why every orchestration example under `examples/` runs only
from its own directory. Losing its `not` prints that explanation for absolute
paths and withholds it from relative ones, which are the only case it exists
for.

The exception was sampling precedence: `source.sampling or sampling_config`
becoming `and` applies the global config to a source that declared its own, so
a source configured to read 2 rows reads 50 and every metric afterwards is
computed over a subset nobody chose.

Chasing its last two survivors found a guard that cannot fire at all -- the
empty-schema warning needs `not final_schema` and `cols != "None"` to hold
together, and only `cols: "None"` empties a schema. That is now written at the
site rather than left for the next reader to re-derive.

The reliability primitives were measured next, because this document calls
them "the thing that is supposed to work when everything else is failing" and
lists them at a reach of one to five test files. Reach turned out not to
predict much: `cancellation/token.py` was already 8 of 8 and
`timeout/context.py` 18 of 19, both at a reach of two. **Reach counts files,
not rigour**, and this table is the better instrument.

`ratelimit/bucket.py` is the entry worth reading twice, because it corrects
earlier work in this document. Its wall-clock assertions were replaced with
stats-based ones to stop them failing under `-n auto`; that fixed the
flakiness and left the module at 75%, with every survivor *arithmetic* -- the
refill, the delay, the running mean. Counting throttles holds the control flow
and says nothing about amounts, which the old timing assertions had been
covering by accident and badly. The answer was not to restore the clock but to
*supply* one: patching `time.monotonic` and letting `asyncio.sleep` advance it
makes the arithmetic exactly assertable, deterministically. Deleting a flaky
assertion is not the same as replacing what it was holding.

`dag.py` and `resilience.py` were both already strong -- 22 of 24 and 14 of 16
-- and their survivors were the two shapes that recur throughout this table: a
two-clause validation that only fires when *both* clauses hold (`not alias or
not column`, so `.cust_id` and `orders.` pass as join keys), and a boundary
that reads as a promise (`max_failure_percentage: 0.5` says up to half may
fail, so exactly half is inside the budget).

One survivor there was worth the misreading it caused. `total_count > 0`
looked like part of the percentage comparison and is actually the guard on its
division: `record_result` can be called before any total is known, and
weakening the guard turns the first failure under a percentage policy into a
ZeroDivisionError. A test written for the wrong line passes and leaves the
mutant alive, which is the signal that the test is not pointed where its
author thought.

`metric_loader.py` is the entry that stops short on purpose, and the reason
belongs in this table as much as any score. Two of its survivors were real and
are killed: a plugin that registers nothing must be refused by name -- `==`
becoming `!=` credits it with every *other* module's metrics, which is never
empty, so the guard cannot fire and a broken extension installs silently --
and an empty `metric_packages` entry must be named as a config mistake rather
than handed to `importlib`.

The remaining seven are argued. Three guard branches whose whole body is a
debug or info log; three that choose between restoring a cached module's
registrations and reloading it, where both paths converge (measured: the same
86 metrics after a discover, clear, rediscover cycle) and what the choice
protects is object identity that no registry assertion can see; and one
`isinstance` check that `RootConfig` makes unreachable by typing the field
`list[str]`.

Forcing those would raise the number and hold nothing. **A score is evidence,
not the goal** -- the goal is that every survivor has been read and has an answer.

`planning.py` was measured last of the core modules and is the one where the
consequences are furthest from where they would be noticed. A plan is
immutable and `plan_id` is a hash *of* it, so a field that quietly empties does
not merely lose information -- it changes the identity two runs are compared
by, and a stored baseline stops matching a config that has not changed.

Three of its survivors were of that kind. `capabilities or ()` becoming `and`
records no capabilities for a metric that declares them, which is what
preflight compatibility is checked against, so an incompatible metric and scope
pass planning and fail at run time as a metric error blamed on the data.
`planned != current or planned.implementation_ref is not current.implementation_ref`
becoming `and` stops the plan noticing a *swapped implementation*: since
`implementation_ref` is `compare=False`, two identities naming the same plugin
at the same version are equal while pointing at different objects, and the
object check is the only thing that sees a reload or a shadowing
distribution. And the loader-identity guard credits a `.sqlite` source with a
loader it never calls, because `get_loader(".sqlite")` happens to answer.

Writing one of these tests demonstrated the check it was about: planning
*refused* `value_anomaly_zscore` under `each_column`, because that scope
provides ITERATES_OVER_COLUMNS and not ordering. The test uses `grouped`,
which provides both.

`anomaly/detectors.py` measured 46 of 90 -- the lowest baseline in this table,
in the module that decides whether `heldtospec watch` raises an alert, at a
reach of one test file. It is the sharpest instance of the point made above:
**reach counts files, not rigour.**

The surviving half had one shape, and it is the `ratelimit/bucket.py` finding
again in a different module: **the control flow was held and the amounts were
free.** Every test asked *whether* a value was an anomaly; none asked *how
much*. So `is_anomaly` was pinned everywhere while the numbers around it moved
untouched -- which multiplier each `sensitivity` maps to, where the boundary
sits, where the severity bands step, what the score counts, and every
statistic `learn` writes down.

Twice is enough to name it. Wherever a function returns a judgement alongside
the evidence for it, the judgement is what the caller branches on, so it is
what a test reaches for -- and the evidence, which is the part a human reads,
goes unasserted. `ThresholdViolation` has the same shape (a verdict, plus the
`value` and `threshold` that produced it), and so does every metric result
carrying a number beside its outcome. Worth checking for first in whatever is
measured next: find the returns that carry both, and see which half the suite
is asking about.

The magnitudes are not decoration. `sensitivity: high` is a promise about how
far a metric may drift before somebody is woken up; the severity band decides
whether that happens at 3am; the score is the column an operator sorts by. All
three could be changed without a test noticing.

Two things made the fix stick. The multipliers are read back through
`expected_range` -- what the detector *published* -- rather than by calling the
private lookup, so a test cannot keep passing after its result stops being
used. And IQR's hand-rolled quantile is checked against
`statistics.quantiles(method="inclusive")` over random samples: a second
implementation of the same definition is an oracle, whereas numbers read off a
run and pasted into a test are a transcription of the bug.

The last cluster was the `or`-chain again -- the shape this document has now
recorded in `ingest/utils.py`, `ingest/core.py`, `dag.py`, `planning.py` and
here. Each detector guards on `a is None or b is None`, only the all-missing
case was ever tried, and past the guard the failure is a `TypeError` from
`None - None` blamed on arithmetic rather than on the baseline file. It has
two real causes here -- changing `algorithm:` against a baseline keyed by
metric rather than by algorithm, and a hand-edited JSON baseline whose every
field is optional by construction.

The rest of the `anomaly` package was measured with it, so the whole `watch`
path is now covered end to end. `baseline.py` and `models.py` both started
high, and their survivors were all the same kind: **the case that only arises
when something has already gone slightly wrong.** A legacy entry belonging to
a different metric. A record that will not parse. A score that fell off the
bottom of the scale instead of the top. None of them is a path a working
system takes, which is exactly why they were untested -- and why each one
loses data quietly rather than loudly.

`baseline.py` produced the one defect of this round, and how it survived is
worth recording. `load` looks up two keys -- the canonical identity key, then
the pre-0.3.0 delimiter key -- and two earlier commits had already fixed this
same "a record we cannot parse is a baseline we do not have" behaviour in
`list_baselines` and in the canonical lookup. The legacy lookup stayed broken
because it is a *second* lookup inside a function whose *first* lookup was
covered: reach measured at the function level said the code was tested. Nine
test files touch this module. **A fix applied to the readers that had tests is
not a fix applied to the behaviour**, and the reader left behind was the
migration path -- the one place a record the current model rejects is most
likely, since it exists to read files an older version wrote. All three
readers now go through one `_parse_record`, so the decision is made once.

`metrics/stats.py` was measured next, as the largest module in `metrics/` and
the one where the survivor shape above predicted the most: eight metrics that
each return a number a user has configured a bound against. Twelve of its
twenty-six survivors were a `<` widened to `<=` or a `>` to `>=`, and every
one of them was the comparison written into somebody's config file.

The construction that killed them generalises, and is worth reusing. Each of
these metrics publishes what it measured in `details` -- `q1`/`q3`/`iqr`,
`mean`/`std`, `actual_value`, `correlation` -- and none of those depends on
the threshold. So rather than contriving a dataset whose quartiles land on
round numbers, **measure once and then configure the bound to be exactly what
came back.** It hits the single input where `>` and `>=` disagree, it needs no
arithmetic in the fixture, and it is literally the case a user meets when they
set `max: 0.85` and their number comes back `0.85`. Reading the published
statistics back also makes the expected counts independent of the code's own
arithmetic, so a metric that added where it subtracts disagrees with the test
rather than with itself.

The defect it found is the sharpest example so far of why a mutation score is
worth the time. `outlier_count(method='zscore')` returned **0** for any column
containing a NaN -- every comparison against a NaN limit is False, so the
filter matched nothing and the count came back clean. `{max: 5}` therefore
passed for exactly the columns it exists to catch, and the dirtier the data
the more certainly it passed.

Then measuring *the fix* found the fix was too narrow. The first version
tested `isnan(mean) or isnan(std)`; mutation split the two halves and showed
that a NaN is one of three ways in. An infinity leaves the mean infinite and
the deviation NaN. Two values at opposite ends of the float range leave the
mean **finite** and only the deviation infinite -- which `isnan` never saw,
and which produced the same confident zero. **The second measurement was worth
as much as the first**, and it is the argument against treating a fix as
finished when its own test passes.

Five survivors are argued equivalent in the test file rather than forced: two
quantiles that polars returns null together or not at all, two entropy
comparisons against values that cannot reach them, and a conjunction whose
operands are already known equal by a guard fourteen lines above it.

`metrics/temporal.py` was measured immediately after, to see whether the
prediction held twice. It did, and more cleanly: every survivor was one of the
four settings that describe a span of time -- which hours count as business
hours, which days do, how long a gap has to be, how old data may get.

The instructive part is a test that was already there. `TestSubSecondFrequenciesParse`
checks five frequency strings against a single five-hour gap, so `5ms`,
`250ns`, `30s` and `1w` all report one gap and all pass, whatever they were
parsed as. It was written to fix a real bug -- three unreachable branches --
and it fixed it. It simply cannot see `5ms` being read as five nanoseconds,
because one gap, five hours wide, is longer than every window it is compared
against. **A test written for a bug is aimed at that bug**, and the assertion
that proved the branch is now reachable is not the assertion that proves it is
right.

Pinning a unit needs both directions, and this is the general form of the
lesson. One assertion per unit leaves a misreading in one direction invisible:
one unit apart inside a two-unit window must find no gap, and three units
apart inside a one-unit window must find one. The first catches a unit read
too small, the second a unit read too large. Either alone passes for half the
possible errors.

The two survivors worth naming for their consequences are both ordinary
comparisons. `weekday <= 5` narrowed by one drops **Friday** -- a fifth of
every working week reported as out-of-hours, silently. `hour < end_hour`
widened makes 17:00 business hours in a 9-to-5 window. Neither raises, neither
looks wrong in a diff, and both change a compliance number.

Two mutants are left alive and argued: the `elif weekdays_only and col_type ==
pl.Time` branch has `pass` for a body, so no mutation of its condition can
change anything. It is a comment written as code. The behaviour it documents
is tested directly instead.

`metrics/stability_checks.py` was the third in a row and produced three fixes,
one of which was to a test I had just written.

**A NaN made `value_anomaly_zscore` answer "checked, and fine."** Third
instance of the failure `metrics/stats.py` produced twice, and the worst of
the three, because here the metric's *value* is the verdict: `nan > threshold`
is False, so a column holding a NaN returned `False` -- a boolean that reads
as "measured, no anomaly" -- and any rule gating on it passed. `outlier_count`
at least returned a suspicious zero.

**Two column types passed the guard and failed the arithmetic.**
`cross_run_output_stability` admits anything polars calls numeric or temporal,
then subtracts the max and the min. A `Time` column -- the natural place to
check "did the nightly batch finish at its usual hour" -- and a `Decimal`
column -- what a money column is -- both fell through to the unsupported-types
branch, where the metric returned `value=None` with `error=None`. Downstream
that is not "could not measure" but "measured, nothing to report", so the
threshold was never evaluated. The fix that matters most is not the two types
but the property now asserted over every shape: **no path may return no value
and no error.**

**And a test of mine passed for the wrong reason.** It was written to catch a
loosened `isinstance(end, K) and isinstance(start, K)` and asserted that the
raised `TypeError` names both types. A loosened branch also raises
`TypeError`, and Python's own text for `float(a_datetime)` names both types
too -- so all three mutants survived a test aimed directly at them. Asserting
the whole sentence fixed it. This is the second time in two modules that
measuring my own work found it weaker than it looked, and the pattern is
identical: an assertion that is *satisfied by* the failure it is meant to
exclude. A test that names its target is not the same as a test that
discriminates against it.

Eight survivors are argued equivalent, all for one reason: a guard above them
has already made their branch unreachable. Nothing was forced.

The rest of `metrics/` was measured in the same pass, which finishes the
package: `table_checks.py`, `schema_checks.py` and `correlation.py` each had a
handful of survivors, `string_checks.py`, `consistency_checks.py` and
`completeness.py` were already at 100%, and `validity_checks.py` and
`distribution.py` contain no mutable operators at all.

Two things from that sweep are worth carrying forward.

**A test that could not reach its boundary until the clock was frozen.**
`freshness_check` measures against `datetime.now(timezone.utc)` at call time,
which its own docstring calls "deliberately not reproducible". That is exactly
why no test sat a reading *on* the limit: the clock moves between building the
fixture and reading it, so a timestamp built to be exactly at the bound is
always a few microseconds past. Freezing it needed care -- the metric uses the
`datetime` name twice, once to ask the time and once for `isinstance`, so a
stub answering only `now()` sends every column down the "not a datetime"
branch and the tests pass for the wrong reason. **Where a boundary cannot be
reached, that is a fact about the test harness, not about the boundary.**

**A survivor that looked equivalent and was not.** `pearson_r` guards its
correlation with `col.dtype.is_numeric() and y.dtype.is_numeric()`, and a
`try`/`except` below it already turns a failed correlation into `None` -- so
loosening the guard appeared to change nothing. It changes a great deal:
`pl.corr` returns a real coefficient for Boolean, Date, Datetime and Duration
columns, correlating their physical representation. The guard is what declines
them.

That is worth a decision rather than a test. A Boolean predictor against a
numeric target is a point-biserial correlation, and a Date predictor is a
trend over time; both are statistics a data scientist would expect to get.
Today they come back as `None` with no explanation. The behaviour is pinned as
it stands, with the polars behaviour asserted beside it, so that changing it
is deliberate rather than a side effect of touching the guard. **Checking
whether a survivor is equivalent is itself a review of the code**, and this
one would have been recorded as equivalent on the reasoning alone.

The validator layer was measured next, and it produced the sharpest instance
of this document's recurring finding. `validation/builtin_validators.py` holds
the comparisons that every `min:`, `max:` and `eq:` in every config comes down
to, and **not one of them recorded whether a bound includes the value it
names.** Widening `numeric_value < self.min_value` to `<=` failed nothing.

`min: 0.95` is written by somebody who means "0.95 is acceptable", and a
metric sitting exactly on its bound is not an edge case: thresholds are set to
the number the data already produces, so the boundary is where a gate spends
its life. This is the same shape as `ratelimit/bucket.py`, `metrics/stats.py`
and `metrics/temporal.py` -- control flow held, amounts free -- arrived at
from the opposite end. Those were metrics computing a number; this is the code
comparing it. The gap was in both.

It also produced a construction worth reusing where it applies. There are
**two implementations** of min/max/eq: `check_thresholds` on the main path and
`ThresholdRuleValidator` through the pluggable protocol, and a config does not
say which one will read it. Each is an independent oracle for the other, so
beyond asserting the boundary on each separately they are cross-checked over a
grid of rules and values. A disagreement is a bug whichever side is right, and
no single-sided test can see one. Where a codebase has two paths to the same
answer, making them check each other is cheaper than deciding which is
canonical -- and it catches the failure that actually happens, which is one of
them being edited alone.

Two findings since then are the same shape as each other and worth stating as
one rule.

`metrics/network/source_validation.py` holds the only code in heldtospec that
opens a connection, using addresses taken from the file being validated. Its
SSRF guard had a *strong* test -- a real local HTTP server, asserting that no
request was made -- and that test reaches exactly one of the guard's six
clauses. The docstring names three kinds and the code lists six. Testing each
clause separately found a real gap: `100.64.0.0/10`, RFC 6598 shared address
space, which `ipaddress` calls neither private nor reserved and which cloud
providers use for internal service endpoints.

`evaluation_strategies.py`'s three survivors were the arithmetic behind
`duration_ms` for a batched metric. `test_a_task_result_reports_real_units`
already covers exactly this class of defect -- its docstring is about
arithmetic operators surviving because "nothing looked at the numbers" -- for
`duration_seconds` and `memory_delta_mb` in `pipeline_executor.py`. A
different module, a different unit under a similar name, untouched.

**Reaching one copy of a contract does not reach its siblings**, and the
sibling is where the same defect goes on living. This has now happened four
times: `BaselineStore`'s third reader, `integrity.py`'s three divisions (twice
over), the units pair, and the SSRF guard's five untested clauses. In every
case the first fix was correct and the search for other instances of it was
the step that did not happen.

The batched-duration case also produced a technique worth naming. **A real
clock cannot discriminate there**: the batch finishes in under a millisecond,
so the correct share and a share divided by a thousand are both zero to any
tolerance a test would use. The clock is supplied instead, and the claim that
a real one would not do is asserted, so that replacing the fixture with "just
measure it" fails rather than producing a test that passes against every
mutant. That is the same move as freezing the clock for `freshness_check`, and
the general form is: **when a quantity cannot be observed at a scale where
wrong answers differ, supply the scale.**

`errors.py` measured 31 of 52, the lowest reading since the anomaly detectors,
and the reach list was checked first this time because the last low number
turned out to be one. It was not: widening the reach from nine test files to
sixteen, and from 122 tests to 259, moved the score not at all.

Its second half is the sharper finding, and it is the clearest instance yet of
the failure this whole effort keeps returning to. `_redact_url` strips
credentials out of a URL before it reaches a log line, and the assertion
guarding it was `SECRET not in masked`.

**That assertion is satisfied by every possible over-redaction.** It holds for
`<redacted>`, for the empty string, for a function that returns a constant. So
the other half of the contract -- that enough survives for the message to name
what failed -- was held by nothing, and mutation demonstrates it: one operator
change replaces every valid URL with `<redacted>` and the whole suite still
passes. An operator told "reading <redacted> failed" has been protected from a
leak and handed nothing to act on.

This is the same shape as the `TypeError`-names-both-types assertion recorded
above, and it generalises past both: **a one-sided assertion cannot see
over-correction.** Wherever a test says "the bad thing is absent", something
has to say what good thing is present -- and for a redaction, a sanitiser, a
filter or an escaper, the over-correcting implementation is usually the easier
one to write by accident. The pairs are now written as pairs, and the
one-sided assertion is kept as an executable note asserting that it holds for
output which keeps nothing.

The first half is ordinary by comparison and larger in volume: twenty-two
exceptions fold optional context into `details`, thirteen of those guards
survived, and removing a `not` inverts the contract exactly -- the key written
when nothing was supplied, omitted when something was. The table that fixes it
is checked for exhaustiveness against the module, and that check failed on its
first run over a field that is not a detail at all.

The three notification writers were then measured as a set rather than in
turn, because the sibling rule predicts what a set will contain. It did.
`output/slack.py` came in at 23 of 32 and `output/teams.py` at 18 of 36, and
the two survivor lists were largely *the same shapes*: the config name and its
fallbacks, three plural ternaries each, the guard on whether a violation line
carries a comparison, the truncation notice and the subtraction behind it, and
the conjunction deciding whether a violations section appears at all.

Then the rule caught the person applying it. The commit that fixed Teams --
whose message argued against stopping at the sibling -- omitted one of the
Slack tests, and two mutants survived on exactly that omission. **Knowing the
rule is not applying it**, and the measurement is what said so. That is the
argument for the exit criterion being a measurement rather than a checklist,
made against the author of the checklist.

`output/email.py` is the strongest case of the shape and suggested its own
remedy. It sends `multipart/alternative`, so every one of those contracts
exists **twice in one file** -- once for the text body, once for HTML -- and
the recipient's mail client decides which they will ever see. Asserting each
separately is what had just failed. So the two bodies are cross-checked
against each other instead: if the text says fifteen more violations and the
HTML says twenty-five, one is wrong whichever is right, and no single-sided
assertion can see it.

That is the second time this construction has been the answer, after the two
threshold implementations in `validation/`. The general form is worth stating:
**where a codebase renders one fact twice, make the renderings check each
other.** It costs one test, it needs no decision about which is canonical, and
it catches the failure that actually happens -- one of them being edited
alone. Agreement is not correctness, so the absolute value is still pinned
once, and the case table is checked for exercising both answers, since a table
where nothing is ever truncated makes every agreement trivially true.

`metrics/validity/` was measured next, seven modules at once, and the sweep
produced two lessons about the *instrument* before it produced anything about
the code.

**A low score is a claim about the reach list before it is a claim about the
tests.** `validity/constraints.py` came back at 35%, the lowest reading since
`anomaly/detectors.py`, and the cause was a test file left out of the reach
list -- `tests/unit/test_expr_check.py` covers exactly the branches that
appeared to survive. Measured with it, the module is at 100%. Verifying the
reach is the first move on a surprising number, not the last; without it the
next hour goes into writing a test file for behaviour that is already held.

**And the driver could silently report a score it had not measured.**
`tools/mutate.py` built its worker trees under a fixed `/tmp/heldtospec-mutate`,
and `_make_worktrees` begins by deleting whatever is already at `w0..wN`. Two
concurrent runs therefore delete each other's trees mid-flight. The visible
symptom is the "not in HEAD" refusal firing on committed paths, which is how
it was found. The invisible one is the hazard that refusal exists to prevent
and its comment describes: a worker reading an incomplete tree fails to
*collect*, pytest exits nonzero, and nonzero is indistinguishable from a
killed mutant. Every score in this table was measured serially so none is
affected, but measuring several modules at once is the obvious thing to do and
must not be the dangerous thing to do. Each run now gets its own directory and
removes it afterwards.

The code findings were smaller: a timed reference truncated to midnight, an
awareness mismatch polars would refuse, and a single-value range. All are the
same shape this document has recorded throughout -- a configured quantity
whose exact value nothing asserted.



## Open decisions this work surfaced

Questions the tests raised that are not a test's to answer.

**`validate_metric_capabilities` exists three times, and the two copies
nobody runs are the strict ones.** The preflight gate that decides whether a
metric may run under a scope is implemented in `validator.py` (55 lines),
`cli/introspection.py` (58) and `validation/capabilities.py` (64). Only the
first ships: `planning.py` imports it. `cli/main.py` imports two other names
from `introspection` and never this one, and `validation/capabilities.py` is
imported by a single test file and nothing else in the tree.

The comment in `introspection.py` records the previous round of this -- the
check read an attribute `register()` never sets, so it accepted everything,
and "only the copy in validator.py, which no production code calls, read the
metadata and worked". That parenthetical is now backwards, which is what a
comment about a sibling becomes when the siblings move.

The three agree on every case that reaches production. They differ on an
unknown metric name, where the two unreachable copies refuse and the shipping
one defers to `get_metric_metadata` -- whose error lists every available
metric, which is the better message for a typo. So the divergence is not a
bug, and levelling it would make the error worse.

The question is what to keep. Deleting two functions and repointing two test
files is small, but `validation/capabilities` is a module path that reads
public, and the tests that assert the *strictest* behaviour currently point
at a copy nobody ships -- so consolidating means deciding which behaviour was
meant. `tests/unit/test_the_three_capability_checks_answer_alike.py` holds
the three together until that is decided.

**A config's `metadata:` block reaches no output.** `name`, `version`,
`description`, `author`, `environment`, `tags` and `custom` are documented
"for documentation and tooling purposes", and no tooling can read them: not
the canonical envelope, not the tabular writers, not stdout. The envelope's
own `metadata` key holds run facts -- timestamp, duration, counts, run id --
and the only thing identifying the configuration is `config_identity`, a bare
sha256. So a CI consumer can prove two runs used the same config and cannot
say which config, which version of it, or which environment it was written
for. Adding it is a change to the documented automation contract, hence a
decision rather than a fix.
`tests/integration/test_what_the_config_declares_about_itself.py` pins the
current answer and fails, with an explanation, if it changes.

**A join against a repeated key multiplies rows, silently.** Three orders
joined to a customer table with one duplicated customer come back as four,
and `column_sum` of `amount` reports 700 where the orders total 600. A
`row_count` threshold sees 4 where there are 3. No metric is broken; both are
answering about a frame the configuration did not describe, and the log says
"Dataset built successfully".

This is Polars' documented join behaviour and correct as SQL, so it is a gap
in what HeldToSpec offers rather than a defect in what it does. It matters
here more than it would elsewhere: a tool whose purpose is to say when data
is wrong should not silently produce wrong data on the way in.

Polars can refuse it directly -- `join(..., validate="m:1")` raises when the
right key repeats, and the default `m:m` costs nothing -- so the capability is
one optional `JoinRule` field away. It is a config-surface addition, so it is
recorded here rather than taken.
`test_nothing_reports_the_multiplication` pins the current silence and is
written to fail, with an explanation, the moment any signal is added.

**`pearson_r` declines four dtypes polars would correlate.** `is_numeric()` is
False for Boolean, Date, Datetime and Duration, and `pearson_r` records `None`
for each -- but `pl.corr` returns a real coefficient for all four, correlating
their physical representation. A Boolean predictor against a numeric target is
a point-biserial correlation; a Date predictor is a trend over time. Both are
statistics somebody supplying those columns would expect to get, and today
they get `None` with no explanation of why that column was skipped.

The narrow fix is a sentence in `details` saying which columns were declined
and on what grounds. The wider one is admitting some of these dtypes, which is
a change to what the metric means and to what a `min_abs_correlation` gate is
computed over. Either is a maintainer's call, so
`TestTheDtypesItDeclinesEvenThoughPolarsWouldAnswer` pins the present answer
and asserts the polars behaviour beside it, so a change is deliberate rather
than a side effect of touching the guard.

**`regex_match` runs two regex engines and the column's dtype picks which.**
Rust's engine is linear in the input, which is why it is tried first: a
user-supplied pattern handed to Python's `re` can backtrack for hours. But the
choice is made by `any(not isinstance(value, str) ...)`, so a column of
strings goes to Rust and a column of anything else goes to Python -- the
engine rides along with the dtype rather than with the pattern.

The two are not the same dialect:

    [[:digit:]]   String column of "123", "456"   ->  100.0
    [[:digit:]]   Int64  column of  123 ,  456    ->    0.0

Rust supports POSIX character classes and `re` reads them as a nested set. The
mirror case is `a$` against a value ending in a newline, where Python matches
and Rust does not. So the same pattern can mean two things in one config
depending on which column it is pointed at, and nothing says so.

Neither fix is free. Always using `re` gives up the linear-time guarantee the
fallback was built for. Always using Rust means casting dates and numbers to
text by Polars' rules rather than Python's `str()`, which the code avoids
deliberately -- `details['dtype']` exists to record what was matched against.
A third option is to document the dialect and validate patterns against it.
`test_which_regex_dialect_a_column_gets.py` pins both engines' answers so the
difference is visible rather than latent.

## An expired mutant is not a killed one

The driver runs each mutant against the reach with a time limit and treats an
expiry as a detected change. That is right for a mutant that causes a hang,
and it was wrong in a way that inflated scores silently.

The limit was a fixed 300 seconds. When the *reach itself* runs near that,
every mutant expires, every expiry counts as a kill, and the run reports a
perfect score it never took. `history/store.py` returned **6 of 6 against a
reach that takes 379 seconds** -- a measurement of nothing, printed in the
same format as a real result.

Re-measured with a limit derived from the reach, it is genuinely 6 of 6. The
number was right by luck, and that is the whole point: **nothing could have
said which**, and the same shape at 210 seconds -- `config/models.py`, with
ninety seconds of margin -- was one slow mutant away from the same defect.

Three changes. The limit is now four times the unmutated reach with a floor of
300, so it scales with what is being measured. Expiries are counted and
reported separately, because a mutant that expired was not shown to be
detected, it was not observed at all -- "could not look", not "found nothing".
And a run with any expiry **refuses to be recorded**: the baseline is
evidence, and an upper bound entering it as a score is the same error one
level up.

This is the third defect found in this project's own instrument, after the
shared scratch directory and the table parser that reported its own document's
other tables. Each was found by using it rather than by reading it, and each
had been producing wrong output for some time. An instrument that grades tests
needs grading, and the grade keeps coming back with findings.

## A score without its reach is not reproducible

The ratchet's design records the *reach* alongside the score, and that choice
was justified by argument rather than evidence when it was made. It has since
been tested, and the test is worth writing down because the answer was not the
expected one.

`validation/thresholds.py` was scored **50/51** by an earlier pass, with one
survivor recorded as "a log-only default string". Re-measuring it -- the first
attempt at the decay this document warns about -- returned **49/51**, with a
second survivor at a `not isinstance(column_name, str)` guard.

That reads as decay: a mutant that was killed now surviving, which is exactly
what a photograph left on a page for a hundred commits is expected to do.

It was not decay. The original reach was never written down, so the
re-measurement used a reconstructed one, and it was three files short. Adding
`test_threshold_precedence.py`, `test_violation_log_omits_an_absent_column.py`
and `test_dbt_export_reads_column_thresholds.py` returned exactly **50/51**,
with exactly the recorded survivor.

The finding is not that the score held. It is that **a moved score with no
recorded reach is uninterpretable** -- decay and a narrower reach produce the
same number, and nothing distinguishes them. A photograph with no note of
where the camera stood cannot be retaken.

This is the fifth time in this work that a surprising mutation score turned
out to be the reach list rather than the tests; the others were
`validity/constraints.py` at an apparent 35% that was really 100%,
`output/s3.py` at 12.5% that was 75%, `metrics/processing.py`, and
`errors.py`, where checking the reach first confirmed the low number was real.
Checking reach before believing a score is now the first step, and the
baseline records it so the check is possible at all.

## The checkers, audited against themselves

`docs/OBLIGATION_SURVEY.md` records this repository's **V2** as *Unassessed*:
eight tools sit in `tools/`, they gate the build, and whether each one can
actually fail had never been checked. Teeth-checking at authoring time is a
habit here; seeding a violation against the checkers that already ship is the
retrospective audit, and it had happened nowhere.

It has now. Each tool was handed something it claims to catch, and something
it cannot read, and watched.

| Tool | Fails on a seeded violation | Enumerates | Says when it could not look |
|---|---|---|---|
| `check_maintainability.py` | yes -- a 201-line function | `file:line`, per offender | yes -- `cannot inspect file: invalid syntax` |
| `check_todos.py` | yes -- a seeded `# TODO` | `file:line`, per offender | **no, until this pass** |
| `check_coverage.py` | yes -- against a real report and an impossible minimum | overall, core-line, core-branch | yes -- exit 2 and `coverage report error:`, distinct from a verdict |
| `verify_release_readiness.py` | yes -- a dirty checkout | collects into a list; twelve conditions | not separately tested; fail-closed by construction |
| `check_mutation_baseline.py` | yes -- teeth-checked in its own test | per entry, with `--list` | yes -- `unreadable` is its own state |
| `check_prose.py` | **no, and correctly so** | ranked table | n/a |

Two findings, and the second is the one worth the audit.

**`check_prose.py` cannot fail, and is not claimed to.** The workflow comment
says the measurements are "deliberately heuristic, so the line-level Vale
review is the gate", and the command sits in CONTRIBUTING's documentation
section rather than in the required pre-PR block. It is a report, presented as
one. That is a *correctly absent* checker rather than a missing one -- and the
distinction only exists because the survey asks for it. What would change the
answer: giving it a threshold.

**`check_todos.py` failed the clause the survey says hides.** Handed a file it
could not decode, it exited 0 in silence -- indistinguishable from a clean
tree. Handed a filename that does not exist, the same. The instructive part is
that the tool already applied the right principle in a third place: its `git
ls-files` branch prints to stderr and returns nonzero, with a comment reading
"say so rather than reporting a clean tree we never looked at". One author, one
eighty-line file, three skip paths, and the principle applied to one of them.
**The sibling rule holds within a file as well as across a codebase.**

The two are now distinguished rather than merged. Undecodable bytes are not
source, so the skip is right and is reported without failing; a *named* file
that is absent means a caller asked for a check that did not happen, and that
fails. Three outcomes, asserted to read differently, because a finding, an
unreadable file and a missing one need three different responses.

A third finding came from the same question applied to where the checkers run.
`python tools/check_prose.py | tee prose-quality.md` in `ci.yml` reports
`tee`'s exit status, not the tool's, because GitHub's default `run:` shell is
`bash -e` without `pipefail`. It cost nothing -- that tool never fails -- which
is exactly why it was worth closing: a trap that is harmless today is one
nobody looks at on the day it stops being. It is now a redirect, held by a
test that forbids piping any `tools/` script into anything. The four other
pipes in these workflows are safe and the test does not flag them: their
failing-capable command is the last one, so its status is the step's.

## What a well-tested module's remaining gaps look like

`scopes/` was swept whole -- six modules, 1,678 lines, reach 22 -- because of
its position rather than its score: it decides which rows and columns every
metric sees, so a slice built from the wrong rows makes every number computed
on it wrong, and makes it wrong quietly, with a plausible value.

It came in high. `helpers.py` 25 of 25 and `grouped.py` 6 of 6 held without a
line written. The seven survivors were not scattered through the logic; they
sat at edges -- a boundary comparison, two early-return guards, a branch on
the number of grouping keys. That is the shape a well-tested module's gaps
take, and it is worth naming, because it is the opposite of the shape a
badly-tested one takes. A module at 55% survives in its main paths: the tests
call the function and assert that it returned something. A module at 88%
survives only where the inputs are hard to reach, which means the remaining
work is fixture design, not assertion design.

Five were real:

- `_sampling_advice` guards on `opts.n is None or rows is None or opts.n <=
  rows`, three clauses and a boundary, and none of the four was held. The
  advice exists because a fixed `n` on a table that varies in size dies with
  Polars' own message, which names `with_replacement` -- the one way out that
  changes the statistics -- and neither of the two that do not. The boundary
  is the interesting half: `n` equal to the row count is a sample that works,
  and advice there would teach the reader to skip the advice that matters.
- `_validate_range_columns` returns early on `not column_range or not
  available_columns`, and both halves were free. Tightening it either sends
  `None` to `str.split`, or checks every named column against an empty schema
  and reports all of them missing from a range that may be correct.
- The correlation scope's `len(opts.group_by) == 1` decides whether slice
  metadata carries `region="north"` or `region=("north",)`. Everything
  downstream keys, groups and prints on that field.

Two are equivalent, and were checked rather than assumed -- `min_ts is None
or max_ts is None` over a single column, whose two operands are the same
predicate written twice; and `len(filtered) < len(in_range)`, where the case
the mutant adds is a `select` of the list the frame already has.

The fixtures were chosen against a pattern in four of this session's own
tests, each of which passed while holding nothing because the fixture
collapsed the distinction under test: a duration starting at zero, where
`end - start` and `end + start` agree; a metric name that appears nowhere, so
absence proves nothing; a message both branches produce. The rule that falls
out is short enough to apply every time: **pick inputs where the correct and
the mutated answer differ in shape, not merely in value.** Two grouping
columns rather than one, so a collapsed branch returns the wrong type. A row
count that is neither zero nor equal to the sample size, so neither the
boundary nor the empty case can stand in for the general one.


## A reach of zero is not the same as a score of zero

`planning_bindings.py` was the only surface in the risk table carrying a
reach of **0**: no test file named it. It holds the six preflight checks that
decide, before any data is read, whether a metric may bind to the scope and
columns it was given -- so a wrong answer there is a run that either refuses
a valid config or accepts one that dies later on real data.

Measured through whatever `planning` tests happened to walk over it, it
scored 18 of 23. That is the finding. A module nothing tests directly is not
therefore untested; it is tested *incidentally*, and incidental reach covers
main paths well because main paths are what the callers exercise. What it
does not cover is the conditions -- and all five survivors were disjunctions.

Two decide whether a metric receives the arguments it declared:
`task.references and ("references" in signature.parameters or
accepts_kwargs)`. Relax the left half and a metric requiring `references`
binds against a task that supplies none, so the config error preflight exists
to catch reappears at run time as a `TypeError` on real data. Relax the right
half and a correctly configured cross-table task is refused for a call that
would have worked.

Three decide which columns a rule reaches, through `column == pattern or
fullmatch(column)` in two places. The regex half is the ordinary case; the
literal half is the escape hatch for a column whose *name* contains regex
metacharacters -- a column named `a+b` does not match the pattern `a+b`. The
two places differ in how they fail, which is why both needed covering:
`_validate_column_bindings` raises "matches no resolved column", loud and
diagnosable, while `_columns_for_metric` silently falls back to
`default_metrics` and computes the configured metric on the wrong set of
columns.

The tests are unit tests on private helpers, which the taxonomy would
normally argue against. It is right here for a specific reason: the module is
*entirely* private helpers, its callers sit three levels of `planning` away
from the decision, and a reach of 0 is precisely the argument for naming
something directly rather than hoping to arrive at it.


## Forty-six tests passed while five defects sat underneath

**Correction.** This section previously said `heldtospec.testing` "had no
tests" and "carried a reach of 0". That was wrong, and the error was mine: the
sweep I used matched dotted module paths (`heldtospec.testing.generators`),
and every test of this package imports it through the package instead
(`from heldtospec.testing import ...`), because `__init__.py` re-exports the
four submodules with `import *`. A reach metric that cannot see a package
re-export undercounts, and I reported the undercount as a finding.

The truth is more useful than the claim was. `tests/unit/test_testing_module.py`
(30 tests) and `tests/unit/test_testing_helpers_are_usable.py` (16) already
covered this package. All forty-six passed, and five real defects sat under
them.

`heldtospec.testing` exports twenty-five names -- data generators, temp-file
writers, a config builder and five assertion helpers -- for plugin authors to
test their plugins with. It is a bad place for a silent defect, and not
because our suite would go red. It is because *other people's* suites go
green. A helper named `assert_validation_failed` that accepts a passing
result is load-bearing in every downstream project that trusted it, and
nothing in those projects can detect that.

The five, four of them the same shape -- the function returns data other than
what it was asked for, without a word:

- `generate_dataframe_with_nulls` passed one `seed` to every column, so
  `Random(seed).sample(range(rows), k)` drew *the same indices* whenever the
  fractions matched. Two columns at 0.5 over ten rows nulled the same five
  rows, so five rows carried a null instead of the seven or eight
  independent draws give.
- A null fraction naming a column the frame lacks returned the frame
  unchanged and said nothing.
- `generate_null_column` inferred its dtype from the values, so a
  fully-nulled Int64 column came back as `Null`.
- `create_sample_dataframe` did the same, and starker: the caller writes
  `{"id": "int"}` and at `nulls=1.0` got a `Null` column -- the one place
  the type was stated outright is the place it was dropped.
- `assert_dataframe_equals` accepted and documented `check_column_order`,
  applied it to its own comparison, then handed the frames to Polars'
  `assert_frame_equal`, which enforces order regardless. A caller who
  switched the check off got a failure they could not switch off, whose
  message contradicted the argument they had just passed.

**Why forty-six tests missed all five.** The existing test of the null
injector calls it as `null_columns={"a": 0.4}` -- one column. The defect is
that two columns at the same fraction get identical masks, and a
single-column fixture cannot express it. That is the exact failure this
document has now recorded four times in my own work: *a fixture value that
collapses the distinction under test*. It is the most common way a real test
holds nothing, and it is invisible from inside the test, which reads as a
perfectly reasonable exercise of the function.

The same shape explains the others. A test that asserts
`generate_numeric_column(dtype="int").dtype == pl.Int64` never asks what
happens at `nulls=1.0`; a test that compares two identical frames never
passes `check_column_order=False`.

Two rules came out of writing the replacements.

**An assertion helper has to be tested in both directions.** A test that
calls `assert_validation_passed(good_result)` and checks it does not raise is
satisfied by a function body of `pass`. Every assertion is now checked for
what it accepts *and* what it refuses. Ruff caught one of mine that had lost
its `assert` and was evaluating a comparison into the void -- in the file
whose whole subject is one-sided assertions.

**Validation guards need the edge, not just the error.** My own first pass
wrote every error case and skipped every boundary, so all six `rows < 0`
checks survived widening to `rows <= 0`: nothing said a generator must be
able to build an empty frame. Same for `min_val == max_val`, `length: 0`, and
a category weight of exactly 0.0 -- the only way to ask for a value that
exists in the schema and never in the data. The sharpest: `[1.5, -0.5]` sums
to exactly 1.0, so the sum check cannot catch it, and `random.choices`
accepts negative weights without complaint and returns a distribution nobody
asked for.

Two rough edges are recorded rather than changed, both in `create_temp_config`
and both API shape rather than wrong behaviour: `{"path": "a.csv"}` is a
complete source in the shorthand form and the identical dict inside `files:`
is refused with a raw five-error Pydantic dump; and a task naming its dataset
twice is correctly refused, but by an extra-field error that does not mention
the conflict.

## Where a fact is rendered twice, the renderings must check each other

`evaluation_results.py` holds one half of a contract whose other half
`planning_bindings.py` holds. Both answer "which metrics does this column
get". Planning answers it before any data is read, to bind metrics to
columns; evaluation answers it while the data is being read, to decide what
to compute. The strategy table already named their agreement as the property
that matters -- *preflight/run agreement* -- and nothing checked it.

Eight test files exercise `evaluation_results`' helpers, and none of them
compared it with its sibling. (An earlier version of this section said it had
no test naming it. That was my error, from the same broken sweep corrected
above -- and it made the finding sound like a coverage gap when it is
something more interesting: eight files can exercise a function thoroughly
and still miss that another function answers the same question differently.)

They disagreed. Planning tried literal equality and then the regex.
Evaluation chose between the two by searching the pattern for a
metacharacter, so a column whose *name* contained one was only ever matched
as a regex, against itself:

    pattern 'price(usd)', column 'price(usd)'
      planning   -> the metric is bound to the column
      evaluation -> no match; the column gets default_metrics instead

`--validate-config` accepted the rule, the plan bound the metric, the run
computed something else, and the exit code was 0. Column names like
`price(usd)`, `a+b`, `rate%` and `col.1` are what spreadsheet exports
produce.

The general point is about the *shape of the test*, not the bug. Each
implementation was internally consistent: a test written against either one
alone passes, because each does exactly what its own author intended. What
neither can show is that they intended the same thing. So the test is a
differential one -- a single table of (pattern, column, reached) driven
through both functions, with a third case asserting the two answers are equal
regardless of what the table says. That last assertion is the one that keeps
holding if someone later extends the table for one implementation and not the
other.

This is the sixth instance of the same finding in this effort, and by now the
rule is worth stating flatly: **wherever a codebase computes one fact in two
places, the test that matters compares the two places, not either place
against a hand-written expectation.** Reaching one copy of a contract does
not reach its siblings.

The rule has a cheaper form worth applying wherever it fits. `ExitCode` is
the gate contract -- what CI branches on -- and it is written down four
times: the enum, `api._status_for_exit_code`, `api._exit_precedence`, and the
table in `docs/CLI.md`. Only the enum is authoritative. Both maps end in
`.get(code, default)`, so a member added to the enum and nowhere else does
not raise; it is reported as `unexpected_error` at rank 3, a
plausible-looking answer and a wrong one. The documentation does not fail at
all -- it just stops describing the tool, which is the quietest failure of
the four and the one users meet first. All four agree today, so the test
guards drift rather than fixing a defect, and it asserts *coverage* only:
what any particular code means is deliberately not asserted, because that
would be a fifth rendering to keep in step.

Two details of how that test is built matter more than the test:

- The maps are read out of the source with `ast` rather than called. Calling
  cannot distinguish a key that is present from a key that fell through to
  the default, and that distinction is the entire failure being tested for.
- Each of the four checks was verified to fail before it was trusted to
  pass: dropping `CANCELLED` from the status map, `TIMEOUT_ERROR` from the
  rank map, and code 8 from the documentation table were each detected. A
  completeness sweep that has never reported a gap has not been shown to be
  able to -- the same lesson the dispatch sweep in
  `test_no_dispatch_silently_absorbs_unknown_values.py` records after three
  attempts.

A note on the fixture table, because it corrected me rather than the code:
`price(usd)` is *also* a valid regular expression -- a group around `usd` --
so it matches `priceusd` as well as its own literal text. I had written
`False` for that row. Literal-first is a union of the two readings, not a
choice between them, and the honest way to record that was to fix the
expectation rather than the rule.


## A reach metric that cannot see a package re-export undercounts

Twice in one session I reported a module as having no tests when it had
dozens, and both times the cause was the same sweep. It matched dotted module
paths -- a test "reaches" `heldtospec.testing.generators` if it mentions that
string -- and every test of that package imports it as
`from heldtospec.testing import ...`, because `__init__.py` re-exports the
submodules with `import *`. Forty-six tests were invisible to it. The second
case was worse in a quieter way: eight files exercise `evaluation_results`'
helpers by importing the *functions*, never the module name, so a
module-path sweep saw none of them.

The measurement was wrong in the direction that flatters the finding, which
is the direction to distrust. "This module has no tests" is a more striking
sentence than "this module has tests that do not hold it", so it wanted less
checking than it deserved, and I gave it less.

Two corrections follow from it, and only the second is about tooling.

**Sweep for symbols, not module paths.** A module's test reach is the set of
tests that exercise any name it defines, by whatever route -- package
re-export, a function imported directly, an integration test that never names
anything. Anything narrower measures import style.

**A reach of zero should raise suspicion of the sweep first.** This document
already records the same lesson about mutation scores: *a surprising score is
a claim about the reach list before it is a claim about the tests*. A
surprising **reach** deserves the identical treatment, and I applied the rule
one level too shallow -- I checked the reach list when the score looked odd,
and not when the reach itself did.

What survives the correction is the part that mattered. The defects were
real, and the reason the existing tests missed them is sharper than absence:
the test of the null injector called it with `null_columns={"a": 0.4}`, one
column, and the defect is that two columns at the same fraction receive
identical masks. A single-column fixture cannot express the distinction. That
is not a gap in coverage; it is a fixture that collapses the property under
test, which is the failure this document has now recorded five times,
four of them in my own work.


## When two paths return the same value, the observable is the side effect

`migrate/gx/mappings.py` came in at 28 of 29 -- a well-tested module -- and
the work there was a defect the score could not have found, plus a survivor
that hid in a way worth recording.

The defect first. `mostly` is the whole of the unit conversion this module
exists for: a fraction in Great Expectations, a 0-100 percentage here, and
the number deciding what every migrated check will accept. A migration is
trusted because nobody re-reads its output -- the point of running it is not
to write the config by hand -- so a `mostly` that lands wrong produces a
suite that looks migrated and gates on something else.

`"mostly": null` killed the whole command. An absent key falls back to 1.0,
but a key *present* with a null returns that null from `dict.get`, so
`float(None)` raised `TypeError` naming no expectation and no file. Exported
suites carry explicit nulls where a tool serialised a default, and the parser
passes `kwargs` through verbatim. Separately, `mostly: 50` -- from someone
who meant fifty percent -- became a 5000% threshold no percentage metric can
reach, so every migrated check on that column failed forever for a reason the
config does not show.

Neither was reachable from the module's own tests, because both require
asking what a real *exported* suite contains rather than what a well-formed
one should. That question is not one mutation testing asks. Mutation grades
the assertions against the code that exists; it cannot tell you the code is
missing a branch, and a module at 96.6% can still crash on its most ordinary
malformed input.

The fix direction is worth stating because I got it wrong first. Every
unusable value now resolves to 1.0, *all values must pass* -- what an absent
`mostly` means and the strictest reading available. My first version clamped
to the nearer bound instead, which sends `mostly: -0.5` to 0.0, the most
permissive threshold there is; the docstring claimed the strict end while the
code took the lenient one. **A migration that guesses leniently hands back a
suite that passes on data the original refused, which is worse than one that
fails loudly.**

Then the survivor, which is the general lesson. The range check
`0.0 <= fraction <= 1.0`, narrowed to `<` at the upper end, survived
everything -- because a mutant that calls `1.0` out-of-range returns 100.0
for it *anyway*, through the strict fallback. Two paths, one value. Any test
asserting the number passes against both, and would hold nothing.

What separates them is that the mutant *warns*. So the assertion that kills
it is the absence of a log line, not the presence of a result:

> When two code paths converge on the same value, the observable that
> distinguishes them is a side effect, not the return. A test that checks
> only what came back cannot see the difference.

It is worth killing rather than arguing equivalent, on the same grounds as
the sampling advice in `scopes/`: `mostly: 1.0` is the commonest value a
suite spells out, and a warning that fires on well-formed input teaches its
reader to ignore the warnings that mean something.


## A fixture has to tell every answer apart, not just the right one from one wrong one

`metrics/validity/ranges.py` produced one real defect and one lesson about
fixture design that is sharper than anything else recorded here.

The defect: `numeric_precision` scored a column of pure NaN at **100.0**,
perfect precision, so a `min: 100` gate passed on data that is entirely
garbage. Polars evaluates `NaN == NaN` as True and reports `is_not_null()` as
True for NaN, so a NaN landed in the denominator and then passed the equality
against its own rounded self. Every reader who knows IEEE arithmetic reads
that code as already correct, which is why it survived; the test file pins
the Polars behaviour as its premise rather than assuming it. This is the
fourth instance of NaN silently passing a gate in this codebase, after
`stats.py`, `anomaly/detectors.py` and `stability_checks.py`.

Its sibling in the same file had it right, and the tests assert **the
agreement rather than the numbers**: "numeric_precision returns 66.67" is a
value a refactor can match by accident; "the two metrics reach the same
verdict about the same degenerate column" is not.

Then the lesson. `monotonic_check` takes `direction` and `strict`, so there
are four combinations, and every comparison in its dispatch survived
mutation. The reason is a fixture, and the table is the whole argument:

    frame          inc/strict  inc/loose  dec/strict  dec/loose
    [1, 2, 2, 3]        1          0          3           2
    [2, 2, 2]           2          0          2           0
    [1, 2, 3]           0          0          2           2

`[2, 2, 2]` separates strict from loose but not increasing from decreasing.
`[1, 2, 3]` separates direction but not strictness. Both read as perfectly
sensible monotonicity fixtures. Only `[1, 2, 2, 3]` gives four distinct
answers, and only a frame with four distinct answers can hold a dispatch with
four branches.

The rule this document has been circling all along, stated at its sharpest:

> A fixture must distinguish the correct answer from **every** wrong one the
> code could give, not merely from one of them. A parameter with N settings
> needs an input on which all N disagree.

A further test asserts the four answers *are* distinct, so a later fixture
change cannot quietly make the parametrised cases test less while still
passing. That assertion is the durable part; the four expected counts are
just data.

Two smaller things worth keeping. `range_check`'s dtype guard is
`col_name not in schema or not schema[col_name].is_numeric()`, whose left
clause is dead -- `col_name` is `schema.names()[0]` -- so the numeric test
carries the whole guard, and nothing reached it. And `value_range` returning
`0` on an all-null column is **not** a divergence from `range_check`
refusing the same input: one is a count, where zero violations over zero rows
is well defined, and the other a percentage, where an empty denominator is
not. Checked rather than assumed, and pinned so the asymmetry reads as a
division of labour.


## Deliberately absent

Cells left empty on purpose, so a later reader does not mistake a decision for
an oversight. Each names what would make it wrong.

| Technique | Why not | What would change it |
|---|---|---|
| Chaos / Jepsen | No distributed component; a run is one process reading files | A remote result store, or a server mode |
| Linearizability | Parallel execution is internal and its equivalence to serial is tested directly | Anything concurrent becoming externally observable. Note the registry is process-global, which is why `--dist loadfile` is mandatory -- this row is narrower than it looks |
| Load / spike | Not a service. Throughput is benchmarked, memory is soaked | A server mode, or a hosted offering |
| Characterization | For code nobody understands; every module here records its intent | Inheriting a subsystem from outside this history |
| Visual / accessibility | No UI beyond terminal output, which is asserted directly | A web or desktop surface |
| Grammar-based config generation | Malformed configs already fail cleanly (25 of 25), so the cheap half of this is done. Generating *valid* configs to reach the planner is item 3's territory by another route | Evidence that planner paths are reachable only through config shapes the suite does not build |

Recovery is **not** on this list any more. The earlier version dismissed it on
the grounds that a run is a process, which missed that `BaselineStore` already
carries corruption handling -- it preserves an unreadable file as
`.json.corrupt` rather than overwriting it, because a truncated write once
destroyed every baseline for a dataset. That is recovery behaviour, it exists,
and item 6 covers it.
