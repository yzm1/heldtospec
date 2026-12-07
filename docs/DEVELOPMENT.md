# Development guide

This guide describes the repository layout and the normal implementation
workflow. The root
[contributor guide](https://github.com/yzm1/heldtospec/blob/main/CONTRIBUTING.md)
is the source of truth for setup and required checks.

## Setup

HeldToSpec supports Python 3.10 through 3.14; Python 3.12 is the default for local
tooling jobs.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python -m pip install -e packages/heldtospec-llm -e packages/heldtospec-ml -e packages/heldtospec-stats
python -m pip install -r requirements/quality-tools.txt   # CI-pinned Boundver, Bandit, mypy, Ruff
```

## Common commands

```bash
# Tests
python -m pytest tests/ -W error
python -m pytest tests/unit/test_config.py
python -m pytest -k "test_metric"
python -m pytest tests/ -W error --cov=src/heldtospec --cov-branch --cov-report=term-missing

# Static checks
python -m ruff check .
python -m ruff format --check .
python -m mypy src/ packages/*/src/
python tools/check_maintainability.py

# Documentation and package artifacts
python -m mkdocs build --strict
python -m build
python -m twine check dist/*
```

The Makefile provides equivalent convenience targets: `make install-dev`,
`make test`, `make lint`, `make format`, `make typecheck`, `make boundary`, and
`make check`, which runs lint, type check, the Boundver lock check and tests the
way CI does.

## Repository structure

```text
heldtospec/
├── src/heldtospec/             # Core distribution
│   ├── cli/                # Root parser and subcommands
│   ├── config/             # Strict Pydantic configuration model
│   ├── ingest/             # File/database loaders and source plugins
│   ├── metrics/            # Built-in core metrics
│   ├── output/             # Output targets
│   ├── scopes/             # Data slicing strategies
│   └── validation/         # Configuration diagnostics
├── packages/               # Optional ML, LLM, and statistics distributions
├── tests/                  # Unit, integration, e2e, property, and per-area tests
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

`heldtospec.ValidationResult` is the public runtime boundary.
`heldtospec.validation.ConfigValidationReport` is the distinct internal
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

from heldtospec import MetricResult, register


@register(description="Count rows in the current slice", input_mode="slice")
def custom_row_count(frame: pl.LazyFrame) -> MetricResult:
    count = frame.select(pl.len()).collect().item()
    return MetricResult(value=count)
```

Add built-in metrics under `src/heldtospec/metrics/`, tests under `tests/metrics/`
or `tests/unit/metrics/`, and the registry-backed inventory in
[`METRICS.md`](METRICS.md). External bundles use the `heldtospec.metrics` entry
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
examples. Scope implementations live under `src/heldtospec/scopes/strategies/`;
external scopes use the `heldtospec.scopes` entry point. See
[Custom Scopes](CUSTOM_SCOPES.md).

## Running the CLI

Pipeline execution is the root command; there is no `run` subcommand.

```bash
python -m heldtospec -c examples/ex_basic.yaml
python -m heldtospec -v -c examples/ex_basic.yaml
python -m heldtospec -vvv -c examples/ex_basic.yaml
python -m heldtospec -c examples/ex_basic.yaml --validate-config
```

Use `python -m heldtospec --help` and `python -m heldtospec <subcommand> --help` for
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
python -m boundver validate-config
python -m boundver verify --source working-tree --transitive
```

The working-tree profile is for local iteration. The pre-commit hook verifies
the staged index, the pre-push hook verifies `HEAD`, and CI verifies the same
committed snapshot with `--source head`. For an intentional contract change,
update the compatibility documentation and regenerate with:

```bash
python -m boundver generate --source working-tree
python -m boundver verify --source working-tree --transitive
```

`boundary.config.json` splits the package by subsystem: the core facade, each
subpackage with a documented import surface (`config`, `ingest`, `output`,
`scopes`, `hooks`, `generate`, `contracts`, `metrics`, `cli`), and the CLI
features with none (`infer`, `profile`, `diff`, `migrate`, `builder`, `lineage`,
`validation`). A drift report therefore names the subsystem that moved, and
whether only its behavior moved or its import surface too. `examples/plugin-template`
is declared a vendored copy of the scaffold and must stay byte-identical.

Three artifacts are generated, and Boundver records a receipt binding each
output to its inputs: the configuration JSON Schema (from the config model),
`docs/CLI.md` and the shell completions (both from the parser). Changing an
input makes `verify` fail until the artifact is regenerated and its receipt
recorded again:

```bash
make derived          # run the generators and record the receipts
python -m boundver generate --source working-tree
```

`python -m boundver coverage --source working-tree --strict` fails when a
tracked file is neither selected by a declaration nor excluded with a reason
in `boundary.config.json`. CI runs it; `make boundary` runs it locally.

## Release verification

Use the complete [release runbook](RELEASING.md). It covers the clean-checkout
gate, reproducible artifacts, installed-candidate smoke tests, TestPyPI
rehearsal, protected production publishing, attestations, and post-release
verification.
