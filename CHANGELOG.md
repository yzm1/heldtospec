# Changelog

All notable changes to HeldToSpec will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## Versioning strategy

HeldToSpec follows **Semantic Versioning** (SemVer 2.0.0):
- **0.x.y**: Pre-1.0 development versions; minor versions may contain documented breaking changes
- **0.4.0**: First public release series
- **MAJOR.x.y**: Incompatible API changes
- **x.MINOR.y**: Backward-compatible functionality additions
- **x.y.PATCH**: Backward-compatible bug fixes

Versions 0.1.0 through 0.3.0 were internal development milestones and were
never published; their notes are kept at the end of this file for history.
Version 0.4.0 is the first public release. See
[GitHub Releases](https://github.com/yzm1/heldtospec/releases) for publication
status and verification evidence.

## [Unreleased]

### Fixed

- The Slack and Teams outputs now compare a webhook URL's parsed host when
  choosing how to mask it in logs. A relay URL that only mentioned
  `hooks.slack.com` or `office.com` in its path or query was logged as if it
  were Slack or Teams. The token was masked either way.

## [0.4.0] - 2026-12-07

### Added

- Canonical, versioned `ValidationResult` output shared by the library, CLI,
  history, hooks, and configured output actions.
- Immutable semantic execution planning with deterministic plugin identities,
  plan hashes, source binding, and preflight metric/scope compatibility checks.
- Explicit column, slice, and predictor/target metric input modes.
- Blocking line, branch, and changed-line coverage gates; reproducible package
  builds; installed-artifact smoke tests; API-boundary checks; SBOM and
  provenance generation; and scheduled streaming-memory tests.
- A structural maintainability gate for module size, function size, and branch
  density, enforced locally and in CI.
- Strict static typing now covers the core and every bundled extension package.
- Boundver v3 behavior, boundary, compatibility, and exact release-integrity
  slices, plus separate trusted-publishing paths for TestPyPI and PyPI.

### Changed

- **The project was renamed during pre-release development: Quivra became
  Lydite, then HeldToSpec.** Nothing was published under either earlier name,
  and every public-facing surface now uses the final identity:

  | Surface | Before | After |
  |---|---|---|
  | Python package | `quivra`, `lydite` | `heldtospec` |
  | Console script | `quivra`, `lydite` | `heldtospec` |
  | Companion packages | `quivra-*`, `lydite-*` | `heldtospec-stats`, `heldtospec-ml`, `heldtospec-llm` |
  | Plugin entry-point groups | the six groups under `quivra.` or `lydite.` | the same six under `heldtospec.` |
  | Environment variables | `QUIVRA_*`, `LYDITE_*` | `HELDTOSPEC_*` |
  | Schema cache | `~/.cache/quivra/schemas`, `~/.cache/lydite/schemas` | `~/.cache/heldtospec/schemas` |
  | Local state | `.quivra/...`, `.lydite/...` | `.heldtospec/...` |
  | Default config name | `quivra.yaml`, `lydite.yaml` | `heldtospec.yaml` |

  No compatibility shim is provided and none is planned: no package was ever
  published under the earlier names, so there is nothing installed to keep
  working. A third-party plugin built against `quivra.*` or `lydite.*` entry
  points must re-declare them under `heldtospec.*` to be discovered.

  Entries below this section were written before the rename and were rewritten
  to the new name along with the rest of the tree. They describe the API as it
  is named now, not as it was named at the time.

- Data loading, degradation, timeouts, cancellation, required actions, and exit
  precedence now fail closed while preserving independent partial work.
- Core and satellite packages use a shared, version-aware plugin contract with
  deterministic discovery and duplicate-name rejection.
- Satellite wheels are tested across Python 3.10–3.14, with separate sdist
  installation checks. `heldtospec-stats` is retained as a direct-import
  compatibility package while configured statistical metrics remain owned by
  core.
- Documentation examples, CLI inventories, config schema, metric inventory,
  plugin scaffold, and public imports are checked against the implementation.
- Blocking performance checks compare the base and proposed commits on the
  same runner, dependency environment, generated inputs, and filesystem rather
  than treating a machine-specific snapshot as a portable performance budget.

### Fixed

- A `required: true` Prometheus output that could not be written left the run
  reporting success. Every other bundled file output raises when its
  destination is unwritable, which the `required` policy turns into exit 7;
  this one logged the failure and returned normally, so a monitoring file that
  was never written exited 0. Both export paths now report the failure, and a
  configuration naming a file *and* a push gateway still attempts both before
  failing. The push-gateway message keeps its credential masking and is raised
  without an unmasked cause attached.
- `--plan` reported success for configs the run rejects. It skipped
  config-level checks on the reasoning that a loaded `RootConfig` is
  structurally valid — true of the shape, not of whether the names inside it
  resolve. A task naming an unknown scope planned cleanly and exited 0 while
  the run exited 1.
- `--plan` now checks column references against the schemas it already reads,
  including those inside `scope_options`. A `column_range` naming absent
  columns previously failed at run time as a *metric* error (exit 4), which
  blamed the data for a mistake in the config; it is a configuration error
  (exit 1) caught before execution.
- One JSON log formatter instead of two that disagreed on every field name.
  `HELDTOSPEC_LOG_FORMAT=json` emitted `logger`/`function`/`line` with a naive
  local timestamp from the library and `name`/`funcName`/`lineNo` with a UTC
  offset from the CLI, so a log shipper parsing one got nothing from the
  other.
- A piped results table no longer truncates. Rich guesses 80 columns without a
  terminal — which is CI — and `row_count` rendered as `row_cou…`.
- A default run no longer lists every registered metric name on stderr,
  which was two thirds of everything it printed. The names moved to `-v`.
- The remote pre-flight no longer walks cloud credential chains. It cost 85
  seconds on `abfs://` and 24 seconds on `gs://` before every read. HeldToSpec now skips it on
  protocols where it cannot answer anything unless a byte ceiling exists.
- Output to a stream that cannot hold the CLI's symbols no longer crashes.
  On Windows a pipe or redirect gets the ANSI code page, and the first check
  mark raised `UnicodeEncodeError`, reported as an internal bug with exit 5.
  The same happened under an ASCII locale on Linux and macOS. Characters the
  stream cannot encode are now replaced.
- Memory readings on macOS were 1,024 times too large: `getrusage` reports
  bytes there and kilobytes on Linux. macOS and Windows now read current
  memory through `psutil` when the `memory` extra is installed; without it,
  Windows reports 0 as before.
- Bash completion works with the bash 3.2 that macOS ships, which has no
  `mapfile`.
- On Windows: the interactive builder no longer needs a real console to print;
  `contract prove` names its files without characters Windows forbids; the
  health server fails to start on a port another process holds instead of
  sharing it; Iceberg `file://` metadata locations resolve to a local path;
  and `init` with no terminal names `--non-interactive`, although Windows'
  `NUL` device reports itself as one.
- Ctrl-C on a `--parallel` run exits 9 (cancelled) consistently. A worker
  interrupted inside a metric sent its `KeyboardInterrupt` back to the parent,
  which then exited 130, the code for an interrupt before any run started.
- The "Results written to" line no longer wraps a long path mid-name. Without
  a terminal the console is 120 columns, and the file name a reader copied
  from a CI log was split across two lines.
- On Windows, two tasks caching the schema of the same file at once no
  longer lose one save with an "Access is denied" warning. Windows refuses a
  rename onto a file another rename is still finishing; the cache now retries
  briefly.
- `file_mode` is refused on Windows with a configuration error. Windows sets
  file permissions with ACLs, so the mode was silently ignored.


- Correctness defects across joins, inference, migrations, streaming readers,
  schema caching, scope metadata, metric null/NaN handling, thresholds,
  configured outputs, history, and generated test data.
- Output renderers now consume the canonical result shape and preserve hostile
  or unusual user values without markup injection or secret disclosure.
- Help and version commands no longer emit empty-cleanup diagnostics, and
  config-only validation points users to the real `--validate` option.

### Breaking changes

- `ValidationResult.passed` is a derived, read-only property. It was a
  constructor argument that `__post_init__` overwrote with
  `exit_code == SUCCESS`, so `ValidationResult(passed=False, ...)` silently
  produced a result reporting `passed=True`. Passing it now raises
  `TypeError`; build a failing result by giving it a failing `exit_code`.
  Reading `result.passed` is unchanged.

### Security

- Secrets and credential-bearing URLs are redacted by default in logs and
  output failures, and untrusted values are escaped at renderer boundaries.
- Dependency auditing is a blocking CI gate and CodeQL scans the code; release
  artifacts carry checksums, an SBOM, and build provenance attestations.
- Credentials in a source URL no longer reach the terminal. Redaction covered
  log records only, so a failed load of `https://user:pass@host/data.csv`
  printed the password three times in the error panel, and `--plan` printed
  it for file sources (database URIs were already masked). Error panels,
  subcommand error messages and plan steps are now redacted unless
  `--no-redact-secrets` is given.
- The container image runs as an unprivileged user, installs the package
  without a compiler or the source tree, and builds from an allowlisted
  context, so a local `.env`, virtualenv or Git history cannot enter it.
- Replaced the AGPL-licensed `exrex` core dependency with BSD-licensed `rstr`
  for deterministic regex-based synthetic data generation.
- `regex_match` no longer hangs on a catastrophically backtracking pattern.
  Polars' linear engine is tried first, with Python's `re` as the fallback for
  the lookahead and backreference syntax it rejects. `^(a+)+$` over 20 values
  of 41 characters went from hours to 0.0035s. A pattern that *both* needs the
  fallback and backtracks catastrophically can still hang; the docstring says
  so, and neither `--timeout` nor SIGTERM can interrupt it.
- `research_source_url_validity` now refuses `100.64.0.0/10` as well. Its SSRF
  guard listed six address properties, and RFC 6598 shared address space is
  none of them: `ipaddress` reports it as neither private nor reserved, while
  cloud providers place internal service endpoints in it. `not is_global`
  closes that, and the named properties stay because they do not follow from
  it either -- `224.0.0.1` is multicast and globally scoped at once.
- `bandit` runs on every CI build rather than once, configured in
  `pyproject.toml` where each suppression carries its reason.
- A remote source that answers with HTML where a data file was expected is
  refused. An expired session or captive portal returning a login page with
  `200` was parsed as CSV into a frame of zero rows whose column name was the
  HTML — a green run over no data, or a `row_count` violation blaming the data
  for a fetch that never succeeded.
- The remote pre-flight carries a deadline (`HELDTOSPEC_REMOTE_TIMEOUT`, default
  30s) and refuses a server that accepts a connection and then says nothing,
  rather than letting it through to a read that cannot be interrupted.
- Optional `file_mode` on any output that writes a file, applied before the
  content is written so results never exist on disk under looser permissions.
  The umask default is unchanged.

## 0.3.0 - 2026-01-10 (internal milestone, not published)

### Added
- **Slack Output Plugin**: New `SlackOutput` capability for sending validation alerts to Slack channels via webhooks.
- **Volume Anomaly Metric**: New `volume_anomaly` check for detecting unexpected row count changes with tolerance support.
- Comprehensive FEATURES.md documentation
- Updated all example configs with modern terminology
- `heldtospec.testing` module for simplified plugin development and testing

### Changed
- **Terminology Standardization**:
  - `analysis_task` → `task_name` in output columns
  - `analysis_tasks` → `validate` in config (alias still supported)
  - `data_sources` → `sources` in config (alias still supported)
  - `default_metrics` → `checks` in config (alias still supported)
  - `view_strategy` → `scope` in config (alias still supported)
- DevContainer updated to use pinned Python 3.13 image for reproducibility
- Documentation updated to reflect v0.3.0 terminology across all user-facing docs

### Fixed
- **Inference Generator**: Fixed parameter scaling logic for `column_null_percentage` and `column_uniqueness_percentage` in generated configurations.
- Critical indentation bug in CLI main.py that prevented proper metric discovery
- Column ordering in output (task_name now consistently first)
- Repository cleanup: removed stale benchmark artifacts and loose git objects

## 0.2.0 - 2026-01-07 (internal milestone, not published)

### Added
- GitHub Actions CI pipeline with multi-version Python testing (3.10-3.13)
- Makefile for common dev tasks
- CHANGELOG.md for tracking project changes
- Parquet file format support
- Remote URL support (S3/HTTP) for CSV and Parquet
- `--validate` dry-run mode
- Semantic exit codes (0=success, 1=error, 2=config error, 3=threshold violation)
- JSON and CSV output formats (in addition to markdown)
- `--list-metrics` command
- Rich error messages with helpful suggestions
- Environment variable substitution in config files
- Threshold-based quality gates
- New metrics: ColumnStddev, ColumnMin, ColumnMax, ColumnMedian, ColumnCardinality, DuplicateRowCount
- Performance documentation (docs/PERFORMANCE.md)
- Debugging guide (docs/DEBUGGING.md)
- Contributing guide (CONTRIBUTING.md)
- Security policy (SECURITY.md)
- Code of Conduct (CODE_OF_CONDUCT.md)
- Pre-commit hooks configuration
- Benchmark data generator script
- Test directory reorganization (unit/, integration/, e2e/)
- E2E test suite with 13 comprehensive CLI tests
- Registry enhancement: `@register` decorator now accepts `description` parameter
- Registry enhancement: `@register` decorator now accepts `param_schema` parameter
- CLI `--list-metrics` now displays parameter schema information
- Config model enhancement: Support for parameterized metrics in YAML
- New `ParameterizedMetric` Pydantic model and `MetricSpec` union type
- Parameter validation against metric `param_schema` at config load time
- Helper functions: `parse_metric_spec()`, `get_all_metrics_from_task()`, `validate_metric_parameters()`
- Config v0.2 format with automatic migration from v0.1
- Cross-table references for metrics like referential integrity
- Scopes system (replacing view strategies)
- Output plugins architecture

### Fixed
- Typos in test filenames (`__initi__.py` → `__init__.py`)
- Typo in test data file (`samaple_basic.csv` → `sample_basic.csv`)
- Removed all TODO/FIXME comments from source code

### Changed
- Disabled builder module until Phase 5 (broken imports for Dataset, Estimator, FileSpec)
- Set `BUILDER_AVAILABLE = False` flag in cli.py with clear error message
- Ruff configuration updated to use `lint.*` keys (removed deprecation warnings)
- CLI help text refactored into dedicated help_text module
- Version bumped to 0.2.0 (pre-1.0 development milestone)

### Breaking changes
- **Strategy Names**: Old strategy names (`column_global`, `slice_column_iterative`) are deprecated in favor of scope names (`each_column`, `per_group`). Old names still work but emit warnings.
- **Import Paths**: `from heldtospec.view_strategies import ...` is deprecated. Use `from heldtospec.views.strategies import ...` instead.
- **Builder Module**: Interactive builder (`heldtospec --build-config`) temporarily disabled pending refactoring.

## 0.1.0 - 2025-06-10 (internal milestone, not published)

### Added
- First internal development milestone
- YAML-based configuration for data quality pipelines
- Polars-powered lazy evaluation
- Built-in metrics: null percentage, uniqueness, mean, stability
- View strategies: column_global, grouped_column_iterative, etc.
- CLI interface with markdown output
- Support for CSV and JSON file formats
- Dataset joins via join rules
- Custom metric registration via `@register` decorator
