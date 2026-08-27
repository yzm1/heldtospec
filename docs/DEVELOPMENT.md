# Development Guide

This guide describes the repository layout and the normal implementation
workflow. The root
[contributor guide](https://github.com/yzm1/quivra/blob/main/CONTRIBUTING.md)
is the source of truth for setup and required checks.

## Setup

Quivra supports Python 3.10 through 3.14; Python 3.12 is the default for local
tooling jobs.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

## Common commands

```bash
# Tests
python -m pytest tests/
python -m pytest tests/unit/test_config.py
python -m pytest -k "test_metric"
python -m pytest tests/ --cov=src/quivra --cov-report=term-missing

# Static checks
python -m ruff check .
python -m ruff format --check .
python -m mypy src/
python tools/check_maintainability.py

# Documentation and package artifacts
python -m mkdocs build --strict
python -m build
python -m twine check dist/*
```

The Makefile provides equivalent convenience targets: `make install-dev`,
`make test`, `make lint`, `make format`, `make typecheck`, and `make check`.

## Repository structure

```text
quivra/
├── src/quivra/             # Core distribution
│   ├── cli/                # Root parser and subcommands
│   ├── config/             # Strict Pydantic configuration model
│   ├── ingest/             # File/database loaders and source plugins
│   ├── metrics/            # Built-in core metrics
│   ├── output/             # Output targets
│   ├── scopes/             # Data slicing strategies
│   └── validation/         # Configuration diagnostics
├── packages/               # Optional ML, LLM, and statistics distributions
├── tests/                  # Unit, integration, e2e, property, and feature tests
├── examples/               # Executable configs and extension examples
├── docs/                   # Guides, API reference, and ADRs
└── benchmarks/             # Performance workloads and regression tools
```

## Runtime architecture

The supported high-level lifecycle is:

```text
resolve config → validate → build execution plan → execute
               → ValidationResult → outputs/history/hooks
```

`quivra.ValidationResult` is the public runtime boundary.
`quivra.validation.ConfigValidationReport` is the distinct internal
configuration-diagnostic report and must not be exposed by the CLI, library
API, or output plugins. See
the [quality standard](QUALITY_STANDARD.md) and
[ADR-0031](ADR/0031-best-in-class-quality-architecture.md).

Before the first metric runs, `cli.runner.run_pipeline` calls
`planning.build_execution_plan`. That boundary snapshots the caller's config,
resolves source schemas, scopes, metric parameters and capabilities, column
bindings, validators, outputs, and resource policy, and records the exact
implementation identity behind every registry name. The resulting frozen plan
owns the lazy source graphs used by execution; the executor does not load them
a second time. It also verifies registry identities again after hook discovery
and fails closed if a plugin changed between planning and execution.

Every runtime result includes the deterministic plan fingerprint as
`metadata["plan_id"]`. Add semantic checks to `planning.py`, not as late
branches in the evaluator: an invalid plan must not emit a pipeline-start hook
or compute partial work.

## Metrics

Metrics receive a Polars `LazyFrame` and return a scalar or `MetricResult`.
Threshold pass/fail state is computed by the evaluator, not by the metric.

```python
import polars as pl

from quivra import MetricResult, register


@register(description="Count rows in the current slice", input_mode="slice")
def custom_row_count(frame: pl.LazyFrame) -> MetricResult:
    count = frame.select(pl.len()).collect().item()
    return MetricResult(value=count)
```

Add built-in metrics under `src/quivra/metrics/`, tests under `tests/metrics/`
or `tests/unit/metrics/`, and the registry-backed inventory in
[`METRICS.md`](METRICS.md). External bundles use the `quivra.metrics` entry
point; see [Custom Metrics](CUSTOM_METRICS.md).

## Scopes

Scopes determine how a dataset is sliced before metric evaluation. The
canonical configuration names are:

- `each_column`
- `per_group`
- `table`
- `column_range`
- `correlation`
- `each_row`
- `sampled`
- `partitioned`
- `windowed`

Legacy aliases remain accepted for compatibility but should not appear in new
examples. Scope implementations live under `src/quivra/scopes/strategies/`;
external scopes use the `quivra.scopes` entry point. See
[Custom Scopes](CUSTOM_SCOPES.md).

## Running the CLI

Pipeline execution is the root command; there is no `run` subcommand.

```bash
python -m quivra -c examples/ex_basic.yaml
python -m quivra -v -c examples/ex_basic.yaml
python -m quivra -vvv -c examples/ex_basic.yaml
python -m quivra -c examples/ex_basic.yaml --validate-config
```

Use `python -m quivra --help` and `python -m quivra <subcommand> --help` for
the live parser reference.

## Test placement

- Put isolated behavior tests in `tests/unit/`.
- Put component-boundary tests in `tests/integration/`.
- Put installed-package and real CLI workflows in `tests/e2e/`.
- Put Hypothesis invariants in `tests/property/`.
- Prefer the real public model over partial stand-ins at public boundaries.
- Never skip a test because the implementation is difficult; fix the behavior
  or track a deliberately deferred external dependency explicitly.

## Public compatibility

Public exports are locked by Boundver. Run:

```bash
boundver validate-config
boundver verify --source working-tree --facets boundary
```

For an intentional API change, update the compatibility documentation and
regenerate the lock using the instruction in `.github/workflows/ci.yml`.

## Release verification

Before tagging a release:

1. Run the required checks in `CONTRIBUTING.md` on a clean tree.
2. Verify the config schema and public-boundary tests.
3. Build both wheel and sdist with `python -m build`.
4. Run `python -m twine check dist/*` and install each artifact into a fresh
   environment for an import and CLI smoke test.
5. Update `CHANGELOG.md`, then create the tag that matches the version in
   `pyproject.toml`.
