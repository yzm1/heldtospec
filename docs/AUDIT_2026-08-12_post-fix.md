# Codebase Audit — 2026-08-12 (post-fix re-audit)

> **Status: all findings below have since been addressed.** See
> [Remediation](#remediation-status) at the end for what changed, what was found
> along the way, and what deliberately remains open. The body of this document
> is preserved as written at audit time.

Follow-up to [OSS_READINESS_REVIEW.md](OSS_READINESS_REVIEW.md), run after the 8 commits that fixed CI, lint, and packaging. That review asked "is this worth continuing / is it safe to open source." This one goes deeper now that the surface noise is gone — with CI green and ruff silent, real defects are visible that were previously buried.

Every finding below was reproduced or verified directly against the code. Where a first-pass claim turned out to be overstated, it's marked as such rather than quietly repeated.

## Bottom line

**The verdict from the first review sharpens rather than changes.** The data core is genuinely good and now demonstrably so: `registry.py` 98%, `config/models.py` 97%, `config/loader.py` 94%, `evaluator.py` 88%, `ingest/core.py` 82% — tested with real data and real files, not mocks. That part is worth continuing and is close to solid.

**But everything wrapped around that core — CLI, outputs, docs, packaging — is not launch-ready, and in three places is outright broken in ways a first-time user hits immediately.** The previous review's green CI was necessary but misleading: the test suite passes 1541 tests while an entire shipped subsystem (configured outputs) crashes on every use, because the layer with the bugs is the layer with 15–35% coverage.

**Recommendation: do not publish yet.** The blocking set below is small and mostly mechanical — perhaps a few days of work. The project is closer than the raw finding count suggests, because the failures cluster in one under-tested layer rather than being spread through the design.

## Blocking — a user hits these in the first ten minutes

### 1. Any config with an `outputs:` block crashes the CLI

`src/quivra/cli/main.py:547` iterates `final_config.outputs.items()`, but `RootConfig.outputs` is a `list`, not a dict. Reproduced end-to-end:

```
│ quality_checks │ row_count │ id │ 2 │ each_column │ 3.488 │   ← metrics compute fine
Unexpected critical error: 'list' object has no attribute 'items'
  File "src/quivra/cli/main.py", line 547, in main
    for _out_name, out_cfg in final_config.outputs.items():
AttributeError: 'list' object has no attribute 'items'
```

Exit code 5 (`UNEXPECTED_ERROR`) instead of the true result code. **The entire configured-output plugin system — stdout, webhook, slack, teams, s3 — is unreachable.** Three shipped examples (`ex_custom_outputs.yaml`, `ex_join_validation.yaml`, `ex_slack_output.yaml`) crash. Line 548 (`out_cfg.type`) is wrong too — the list holds plain dicts. Stale code left behind by a config-schema refactor.

This also explains the webhook `NameError` fixed in the previous pass: nothing ever got far enough to reach it.

### 2. `quivra contract verify` crashes

`src/quivra/contracts/mapper.py:234-235` guards the field that exists and leaves the nonexistent one bare:

```python
if hasattr(check, "metric") and check.metric:   # guarded
if check.metrics:                                # AttributeError — no such field
```

`CheckDefinition` fields are `['dataset', 'scope', 'metric', 'expect']`. Verified: `AttributeError: 'CheckDefinition' object has no attribute 'metrics'`. Reached from `cli/contract.py:82`, outside the try block, so it propagates uncaught for any contract producing at least one check. Tests exist but `@patch` the broken function out, guaranteeing it's never exercised.

### 3. The published wheel claims the top-level `metrics` name — and `metrics` already exists on PyPI

`pip install quivra` installs **two** top-level packages: `quivra/` and `metrics/`.

```
$ unzip -p quivra-0.3.0-py3-none-any.whl .../top_level.txt
metrics
quivra
$ curl -s -o /dev/null -w "%{http_code}" https://pypi.org/pypi/metrics/json
200          ← the name is taken (Schibsted, v0.0.2)
```

This isn't cosmetic: `src/quivra/metric_loader.py:165` hardcodes `BUILTIN_METRICS_PACKAGE_NAME = "metrics"` and calls `importlib.import_module("metrics")`, so quivra's built-in metric loading depends on owning a generic name it doesn't own. Anyone with the real `metrics` package — or their own `metrics.py` — gets a broken install, with resolution depending on `sys.path` order. Fix before first publish; renaming to `quivra_metrics` (or vendoring under `quivra.metrics`) is far cheaper now than after release.

### 4. README's own examples fail

- **Threshold example rejected by its own schema.** `README.md:174` shows `column_null_percentage: 0.05`; `ThresholdRule` requires a mapping (`min`/`max`/`eq`). Actual: `ValidationError ... Input should be a valid dictionary or instance of ThresholdRule`, exit 1. `GETTING_STARTED.md` has the correct form.
- **`pearson_r` doesn't exist.** README's Correlation Analysis example → `Metric 'pearson_r' not found`, exit 1. Nearest real metric is `correlation_bounds`.
- **`--out` silently discards output.** `README.md:254` documents `quivra -c config.yaml --out results.csv  # Save to CSV`. Verified: exit 0, **no file written** — `--out` only takes effect for non-default formats; you need `--format csv`. Silent data loss on a documented command is the worst failure mode here, since nothing signals it.

### 5. `quivra run` and `quivra validate` don't exist, but 14 doc files use them

Real subcommands: `init, contract, watch, lineage, generate, diff, profile, infer, migrate, plugins, create-plugin, export-dbt, doctor`. Docs also reference `quivra config migrate` (real: `migrate config`), `quivra migrate from-gx` (real: `migrate gx`), `quivra dbt export` (real: `export-dbt`), `quivra build`, and `--validate-only` (real: `--validate-config`). Heaviest in `PERFORMANCE.md`, `CLI.md`, `MIGRATING_FROM_GX.md`.

### 6. `quivra --version` prints `0.2.0`; the package is `0.3.0`

Hardcoded at `src/quivra/cli/parser.py:245`, disagreeing with both `pyproject.toml` and `quivra.__version__`. Should read from package metadata.

## High — wrong or misleading, but not first-run blockers

### 7. Shipped type stubs describe a schema that doesn't exist

`src/quivra/config/models.pyi:137-138` declares `RootConfig.sources` / `.tasks`. The real model has `data_sources` / `analysis_tasks`:

```
real fields: ['extends','includes','metadata','data_sources','analysis_tasks',
              'document','metric_packages','degradation','outputs','runtime']
'sources' in model? False
```

Because `src/quivra/py.typed` ships, **downstream library users get wrong autocomplete and wrong type-checking**. Worse, `.pyi` takes precedence for mypy, so roughly 230 of the 578 mypy errors are inverted fiction — and this is precisely what hid finding #1 from static analysis. Fixing or deleting these stubs is high-leverage: it makes mypy useful again rather than noise.

### 8. `from quivra.memory import get_memory_usage` raises ImportError

`src/quivra/memory/__init__.py:16-24` exports three names in `__all__` that it never imports. Verified: `ImportError: cannot import name 'get_memory_usage'`. The functions exist at `memory/utils.py:14,38,61` but are unreachable through the public path.

### 9. Every run prints a metric-collision warning

`freshness_check` is defined twice — `src/metrics/table_checks.py:159` and `src/metrics/temporal.py:429` — so every single invocation opens with:

```
Re-registering metric 'freshness_check' with DIFFERENT metadata (overwriting previous definition).
```

It's the first thing every user sees, and it means one of the two implementations silently wins.

### 10. Documented threshold units are wrong by 20×

`column_null_percentage` returns 0–100 (verified: 25.0 for one null in four rows), but `CONFIG_REFERENCE.md:922` documents `max: 0.05  # Alert if >5% nulls`. As written that gate fires on essentially any null. Same file references four metrics that don't exist (`completeness_pct`, `unique_count`, `column_unique_count`). By contrast `docs/METRICS.md` is clean — all 69 documented metrics exist.

## Medium — dead weight and hollow tests

### 11. ~1,450 LOC confidently dead

Import-graph analysis over all 226 modules, cross-checked against entry points and `@register*` decorators:

| Module(s) | LOC | Status |
|---|---|---|
| `output/email.py`, `output/teams.py` | 313 stmts | `@register_output` never runs — `output/__init__.py` doesn't import them. Registry confirmed: `['csv','json','junit','parquet','prometheus','s3','slack','stdout','webhook']` |
| `cli/progress_adapter.py`, `cli/formatting.py` | ~190 | Zero importers anywhere |
| `execution/orchestrator.py` | 242 | Imported only by its own test |
| `testing/`, `stable.py` | ~1,270 | Imported only by their own tests, and not in `__init__.__all__` or user docs |
| `config/v2/`, `migrate/base.py`, `observability/setup.py` | — | Zero external references; `setup_logging` never called |

**Severity note:** I checked whether the dead `email`/`teams` outputs are documented as available — they are **not** (the "email" hits in `CONFIG_REFERENCE.md` are column names in examples). So this is wasted code, not a broken promise to users. Lower severity than it first appeared.

Two subsystems (`ratelimit`, `memory`) are config-schema-only: `rate_limit:` and `memory:` blocks are accepted in YAML and **silently ignored** — no enforcement anywhere. Accepting settings that do nothing is worse than rejecting them.

### 12. The green suite is partly hollow — and hollow exactly where the bugs are

Coverage **72.98%** (11,311 stmts, 3,056 missed) — below the 80% target in `.codecov.yml`. The gap is not evenly spread:

- `cli/main.py` — **34.23%** (the entry point, and where finding #1 lives)
- `validation/converter.py` — 15.25% (runs on every pipeline)
- `cli/completion.py` — 16.51%, `cli/runner.py` — 51.77%
- `output/email.py`, `output/teams.py`, `memory/utils.py`, `cli/progress_adapter.py` — **0%**

Tests that pass while testing nothing:
- `tests/unit/test_cli_validate.py:112` — builds three mocks, **never calls `validate_config`**, asserts nothing. Verified: zero `assert`, zero calls.
- `tests/unit/cli/test_cli_main.py:171` `test_main_version` — body ends in `pass`; never calls `main()`.
- `tests/integration/test_pipeline_degradation.py:92` and `tests/unit/test_cache_functionality.py:191` — bodies are `pass`.
- `tests/cli/test_contract_verify.py:15` — patches every dependency of `verify_contract`, then asserts the value it injected. Tautological, and it's what hides finding #2.

Of the 15 skips, **8 mask unfinished work** rather than environment gaps — the worst being `test_cli_main.py:226` *"run_pipeline refactored to use PipelineExecutor - needs test update."* The skips map cleanly onto the coverage holes: lineage skipped → `cli/lineage.py` 24%; init skipped → `cli/init.py` 23%.

**Good news:** the duplicate-test-name class of bug found in the previous pass is fully eradicated — an AST scan of all 185 test files finds zero remaining, at module and class scope.

### 13. Docs sprawl actively misleads

139 markdown files under `docs/` (44 top-level, 45 plans, 34 ADRs, 10 archive) behind a 7-link README. `mkdocs.yml` has no `exclude_docs`, so **all 45 planning documents are published and search-indexed** while absent from the nav — searching "dbt" returns proposals next to real docs. 30 of 45 plans carry no status field and none carry a "not implemented" banner; seven have titles that read as shipped features. `strict: false` (with the comment "strict mode fails on broken links") hides the fallout, including `README.md:304` → `docs/PLUGINS.md`, which 404s on GitHub (real file is `docs/plugins.md`).

Maintainer-internal files sit in the published tree: `TASK_TRACKER.md` (220 KB, with agent-owner columns), `DOCS_AUDIT.md`, `PRESENTATION_SCRIPT.md` — **and the previous review plus this document**. Anyone browsing `docs/` lands on them.

> **Recommendation for this file and its predecessor:** move maintainer-facing audits out of the published docs tree (e.g. `.github/` or a `maintainers/` directory excluded from mkdocs) before going public, or add them to `exclude_docs`. They're candid internal assessments and read oddly as user documentation.

## Corrections to the previous review

Verifying rather than assuming changed two conclusions:

- **`ratelimit` is no longer "vaporware"** — the previous pass implemented and tested `TokenBucket`. Its accurate description now is *unwired*: it exists and works, but nothing calls it. Same for the `memory` module's config block.
- **The duplicate-function bug class is resolved**, not merely reduced — verified by AST scan across the whole tree, not spot-checks.

## Prioritized plan

**Before any public release:**
1. Fix `cli/main.py:547-548` to iterate `outputs` as a list — restores the entire output subsystem (#1).
2. Fix `contracts/mapper.py:235` (#2).
3. Rename the top-level `metrics` package (#3) — cheapest now, before anyone depends on it.
4. Fix the three README failures: threshold form, `pearson_r`, `--out` (#4). Ideally add a CI job that executes the README quick-start so this can't regress.
5. Global docs sweep for `quivra run` / `quivra validate` and the other renamed commands (#5); fix `--version` (#6).
6. Move maintainer-internal docs out of the published tree; set `exclude_docs` for `plans/` and `archive/`; fix the `PLUGINS.md` link case (#13).

**Shortly after:**
7. Delete or regenerate the `.pyi` stubs (#7) — this is what makes the remaining mypy errors meaningful.
8. Fix `memory/__init__.py` exports (#8); resolve the `freshness_check` collision (#9); correct threshold units and the four phantom metrics in `CONFIG_REFERENCE.md` (#10).
9. Either wire up or delete the dead modules (#11). Either is defensible; leaving them is not, especially the config blocks that are silently ignored.
10. Replace the four vacuous tests, un-skip or delete the 8 debt-skips, and get `cli/main.py` coverage up — that's where the real bugs were hiding (#12).

**Strategic, unchanged from the first review:** the surface area still outruns validation, and the January agent-sprint origin still shows in exactly this pattern — subsystems that look finished, are wired to nothing, and were never exercised by a real user. Getting the core in front of actual users before resuming the ADR backlog remains the highest-value move.

---

## Remediation status

All 13 findings addressed. Verified by reproducing each failure first, then
re-running the same reproduction after the fix.

| # | Finding | Resolution |
|---|---|---|
| 1 | `outputs:` block crashed the CLI | `cli/main.py` now iterates the list correctly; unknown types log available options instead of aborting the run. Regression tests in `tests/integration/test_configured_outputs.py`, including the 3 shipped examples. |
| 2 | `quivra contract verify` crashed | Removed the leftover `check.metrics` branch. Unmocked tests in `tests/unit/test_contracts_mapper.py`. |
| 3 | Wheel claimed top-level `metrics` | Moved `src/metrics/` → `src/quivra/metrics/`. Wheel `top_level.txt` is now just `quivra`. No back-compat shim needed: quivra was never published (PyPI 404). |
| 4 | README examples failed | Threshold example corrected to mapping form on the 0–100 scale; `--out` documented with its required `--format`; `pearson_r` **implemented** (see below). |
| 5 | Nonexistent CLI commands in docs | Swept 27 files. `quivra run/validate/build`, `config migrate`, `migrate from-gx`, `dbt export`, `--validate-only` all corrected. |
| 6 | `--version` said 0.2.0 | Reads `__version__`. Real assertion added (the old test mocked the parser and asserted nothing). |
| 7 | `.pyi` stubs described a fictional schema | Deleted all 6. mypy errors 655 → **439**; the ~216 difference was pure fiction, and mypy now checks the real schema. `py.typed` retained so inline annotations are authoritative. |
| 8 | `quivra.memory` `__all__` raised ImportError | Exports now imported; every `__all__` name resolves. |
| 9 | Duplicate `freshness_check` | The **documented** signature (`timestamp_col`/`max_age_seconds`) keeps the name; the temporal variant became `data_age_hours`. The collision warning on every run is gone. |
| 10 | Wrong units / phantom metrics | `max: 0.05` → `5.0` (0–100 scale) with the scale stated; `completeness_pct`/`unique_count`/`column_unique_count` replaced with real registry names. |
| 11 | Dead code | `email`/`teams` were working code never imported — now registered (11 output types). `runtime.memory` / `runtime.rate_limit` still aren't enforced, so they now **warn loudly** rather than being silently ignored. |
| 12 | Vacuous tests | All four fixed to assert real behavior; `test_metric_loader` updated for the package move. |
| 13 | Docs sprawl | `exclude_docs` keeps `plans/`, `archive/` and maintainer notes (including this file) out of the published site; `docs/plans/README.md` marks proposals as proposals; fixed the `PLUGINS.md` → `plugins.md` link that 404s on GitHub. |

### Found while fixing (not in the original audit)

- **`predictor_target_correlation` was entirely unusable.** No metric could
  consume the `(predictors, target)` pair it yields — `pearson_r` was
  referenced by the README *and* by `tests/fixtures/configs/valid_full_featured.yaml`
  but never existed. Implemented in `src/quivra/metrics/correlation.py` with 10
  tests; a constant column now reports *undefined* rather than a NaN that
  serialises badly.
- **The validator never checked `column_metrics[].cols`.** A config naming a
  column absent from the schema validated as fully valid. It only checked
  `scope_options["columns"]`. Now checks both, keeping the regex/glob exemption.
- **`OutputRegistry.list_available` had unreachable code** after its `return`.
- **Task status logic bug (left open).** In `pipeline_executor.py:327`, a task
  whose own rows contain zero errors is marked `FAILURE` when the exit code is
  `METRIC_ERROR`, because `success_count > 0 and error_count > 0` is false at
  `error_count == 0`. Logged as `"Task completed with 0 metric errors"` — the
  message contradicts itself. Not fixed here: it needs a decision about how a
  task should inherit a pipeline-level exit code.
- **`AnalysisTask(metrics=[...])` is silently dropped.** It is not an alias for
  `default_metrics`; several existing tests pass it and unknowingly run no
  metrics. Worth a follow-up (either alias it or reject unknown fields).

### API boundary

`boundver` (0.10.0) is now configured and wired into CI. A baseline lockfile was
generated *before* this work, and after all of it the `core` slice fingerprint is
**unchanged** (`ee9c1671c05c…`) — confirming that moving an entire package and
fixing two crash paths did not alter the public export surface. Only the
component *path* metadata changed, which the tool correctly flagged as gating.

### Deliberately still open

- **439 mypy errors.** Real annotation debt, now meaningful rather than fiction.
- **`runtime.memory` / `runtime.rate_limit` are not enforced.** `TokenBucket`
  exists and is tested but isn't wired into ingest. Users are now warned.
- **8 debt-skips remain** (e.g. *"run_pipeline refactored — needs test update"*),
  along with the low CLI-layer coverage they cause.
- **`quivra-stats` maintainer contact** (`maintainers@quivra.dev`) still needs a
  decision about whether that domain exists.
