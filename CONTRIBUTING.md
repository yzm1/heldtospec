# Contributing to HeldToSpec

Thanks for helping improve HeldToSpec. Changes should preserve the public API,
configuration schema, CLI behavior, and plugin contracts unless the change is
an intentional, documented compatibility break.

Before starting work, search the existing issues and pull requests. Use the
repository's issue forms for bugs, feature proposals, and questions. Discuss a
significant feature, architecture change, or compatibility break in an issue
before investing in an implementation.

Focused bug fixes, regression tests, documentation corrections, reproducible
performance evidence, and small features consistent with the documented scope
are welcome. Speculative rewrites, hosted-service features, bundled telemetry,
and undocumented compatibility breaks are unlikely to be accepted. When in
doubt, open a feature issue before writing a large patch.

## Development setup

HeldToSpec supports Python 3.10 through 3.14. Create an isolated environment and
install the full development extra:

```bash
git clone https://github.com/yzm1/heldtospec.git
cd heldtospec
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python -m pip install -e packages/heldtospec-llm -e packages/heldtospec-ml -e packages/heldtospec-stats
```

The development extra includes the test, lint, type-check, documentation, and
artifact-build dependencies plus the optional backends exercised by the suite.
The second install adds the three extension packages, which the gate below
tests and type-checks.

## Required checks

Run the checks relevant to a change while developing. Before opening a pull
request, run the complete local gate:

```bash
python -m ruff check .
python -m ruff format --check .
python -m mypy src/ packages/*/src/
python -m bandit -c pyproject.toml -r src/ packages/*/src -q
python -m pytest tests/ -W error          # ~45 min; add -n auto to parallelise
python -m pytest packages/*/tests -W error   # the shipped extension packages
python tools/check_todos.py
python tools/check_maintainability.py
python tools/check_mutation_baseline.py   # recorded mutation scores still describe the tree
python -m mkdocs build --strict
python -m build
python -m twine check dist/*
```

Use `ruff format .` and `ruff check --fix .` for mechanical formatting and safe
lint fixes. Review automated changes before committing them.

The documentation workflow uses Vale to review changed prose. It reports every
finding and blocks added lines that trigger a Google error or a project rule.
Install the [Vale CLI](https://vale.sh/), synchronize the pinned style package,
and review the relevant files locally when editing documentation:

```bash
vale sync
vale --no-exit --glob='*.{md,txt}' \
  README.md CHANGELOG.md CODE_OF_CONDUCT.md CONTRIBUTING.md GOVERNANCE.md \
  SECURITY.md SUPPORT.md .github/ docs/ examples/ packages/ benchmarks/ \
  completions/ src/ tests/
python tools/check_prose.py
```

The pinned Google package supplies the general developer-documentation rules.
Project rules check product naming, sentence-style headings, avoidable filler,
and likely passive voice. The gate covers the Pages site, repository policies,
examples, extension packages, completion guide, benchmark notes, embedded
READMEs, test guides, generated references, architecture decisions, and
`llms.txt`. CI uses added lines as a ratchet, so it does not require a single
change to rewrite the historical corpus.

`check_prose.py` ranks the same surfaces by long sentences, possible passive
constructions, and abstract nouns. Treat those measurements as review signals,
not grammar verdicts; their deliberately broad detectors can produce false
positives.

Changes that add credentials, authentication examples, or generated fixtures
should also run the full-history secret scan after installing Gitleaks 8.30.0:

```bash
gitleaks git . --redact=100 --verbose
```

The repository's `.gitleaksignore` contains fingerprint-specific exceptions
for reviewed synthetic fixtures. Do not replace them with path-wide or
rule-wide exclusions.

Install both local hook stages once per checkout:

```bash
pre-commit install --install-hooks
pre-commit install --hook-type pre-push
```

### Measuring coverage on one module

Use the path form, not the module name:

```bash
pytest tests/unit/cli/ --cov=src/heldtospec --cov-branch --cov-report=term
```

`--cov=heldtospec.cli.init` makes coverage import that module during startup, and
importing part of the package before pytest's plugins have settled panics
Polars' Rust logger:

```
pyo3_runtime.PanicException: Builder::init should not be called after
logger initialization
```

The failure surfaces at collection of an unrelated test file, so it reads as
a broken test rather than a bad flag. CI uses `--cov=src/heldtospec`, which does
not import anything early and does not hit this.

### Docstring examples

`>>>` means the example is executed and checked. `tests/unit/
test_docstring_examples_are_accurate.py` runs every example in the package
and fails if one prints something other than what it documents.

An example that cannot run -- it needs a file on disk, a loaded config, or a
placeholder like `my_metric(df)` -- is written as a plain block instead:

```
.. code-block:: python

    infer_json_prefix("data.json")
    # -> 'results.data.item'
```

The distinction is the point. Before it existed, a rotted example and an
illustrative one looked identical, and 8 of 111 examples documented output
the code does not produce -- including an exception message that the code
never raised and `INFO:` lines that go to the logger rather than stdout.

Every `>>>` example in the package now runs and is checked -- 115 of them,
across 14 modules. The test's `KNOWN_UNRUNNABLE` list is empty and should
stay that way: adding an unverifiable `>>>` example fails, and so does
leaving a stale entry behind after fixing one.

### Running the suite in parallel

The serial suite takes about 45 minutes. `pytest-xdist` is in the dev extras
and cuts that to roughly 12:

```bash
python -m pytest tests/ -W error -n auto --dist loadfile
```

Measured on this suite: 45m37s serial, 12m16s on four workers, 8m11s on
eight, with no failures at either width. CI runs it this way, because the
serial suite had outgrown that job's 45-minute limit.

`--dist loadfile` is not optional. It keeps every test in a file on one
worker, preserving within-file ordering; the metric registry is
process-global and this repository has had tests that depended on what
another file registered. The default `load` distribution splits files across
workers and would surface those as confusing, intermittent failures.

**Keep `parametrize` ids stable across processes.** Every worker collects the
whole suite independently, and if their ids differ xdist does not fail a
test -- it refuses to start:

    Different tests were collected between gw1 and gw14

That has happened here once, from `ids=lambda v: str(v)[:60]` over
`ast.FunctionDef` objects, which put their memory addresses in the ids. The
serial run most contributors use is unaffected, so it appears only in CI, and
the message names no test. Parametrise over strings or other stable values
and look the object up inside the test.

Run serially when a failure needs reading. Workers interleave output, so a
serial re-run of the failing file is usually the faster way to understand it.

### Mutation testing

Not part of the gate -- it is slow and its output needs judgement, not a
threshold. It is here because it earns its keep: coverage says a line ran,
mutation testing says the line *mattered*.

```bash
pip install mutmut
mutmut run          # configured in pyproject.toml
mutmut results      # what survived
mutmut show <id>    # the exact edit that went unnoticed
```

It is scoped to `src/heldtospec/redaction.py`, which is small, security-critical,
and fails silently -- a secret reaching a log looks exactly like one that did
not. Running it over the whole tree means rerunning the suite once per mutant,
which is hours; a narrow target with a fast test file is the version that
gets run in practice.

The first run scored 13 of 49. The suite already covered every line; the tests
asserted the secret was *gone* and nothing more, which a redactor that throws
the whole message away also satisfies. Closing that found three real defects,
including one where an optional group rendered the literal string "None" into
redacted output. It now scores 45 of 47, with the two survivors verified
equivalent and argued in `[tool.mutmut]`.

If you widen it to another module, expect a low first score and read the
survivors rather than chasing the number. A surviving mutant is a question --
"would anyone notice if the code did this instead?" -- and sometimes the
honest answer is no, which is what an equivalent mutant is.

### Tox

`tox.ini` exposes the supported interpreter matrix and the same focused quality
environments:

```bash
tox list
tox -e py312
tox -e py312 -- tests/unit/test_config.py
tox -e lint
tox -e type
```

A bare `tox` runs Python 3.10–3.14 followed by the type and lint environments.
Only interpreters installed on the machine can run locally; CI supplies the
complete supported matrix.

## Running the CLI from a checkout

```bash
python -m heldtospec --help
python -m heldtospec -c examples/ex_basic.yaml
python -m heldtospec -c examples/ex_basic.yaml --validate-config
```

## Repository layout

- `src/heldtospec/`: core package, CLI, built-in metrics, scopes, and integrations
- `packages/`: optional `heldtospec-ml`, `heldtospec-llm`, and `heldtospec-stats` packages
- `tests/`: unit, integration, end-to-end, and property tests, plus per-area suites such as `cli/`, `contracts/`, and `metrics/`
- `examples/`: executable configurations and extension examples
- `docs/`: published guides, API reference, and architecture decisions
- `benchmarks/`: reproducible performance workloads and regression tooling

## Change expectations

- Keep a pull request focused on one coherent change.
- Add regression coverage for behavior changes and bug fixes.
- Update examples and documentation in the same change as a public interface.
- Run `make derived` when you change the config model, the CLI parser or a
  generator. It regenerates the configuration JSON Schema, `docs/CLI.md` and the
  shell completions, and records the Boundver receipts for them; the tests
  enforce an exact match and `boundver verify` rejects a stale receipt.
- Regenerate the Boundver lock only for an intentional public-boundary change,
  and explain the compatibility impact in the pull request.
- Do not weaken or skip a failing quality gate to make a change pass.
- Never commit live credentials, customer data, or other private material,
  including in examples or earlier commits.

By submitting a contribution, you represent that you have the right to submit
it and agree that it will be licensed under the project's
[Apache License 2.0](LICENSE).

The project does not currently require a separate contributor license agreement
or Developer Certificate of Origin sign-off. The contribution terms above and
the repository license apply. Use a descriptive commit message; no particular
commit-message format is required.

See the [development guide](docs/DEVELOPMENT.md) for architecture and extension
details and the [quality standard](docs/QUALITY_STANDARD.md) for release
invariants. [GOVERNANCE.md](GOVERNANCE.md) explains how project decisions and
maintainer responsibilities work, and [SUPPORT.md](SUPPORT.md) routes help
requests.

## Reporting bugs and security issues

Use the GitHub issue templates for ordinary defects. Do not open a public issue
for a vulnerability; follow [SECURITY.md](SECURITY.md) instead.
