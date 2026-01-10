# Contributing to Quivra

Thanks for your interest in contributing!

## Quickstart (Dev Setup)

### 1) Clone + create a virtual environment

```bash
git clone <repo-url>
cd quivra
python -m venv .venv
source .venv/bin/activate
python -m pip install -U pip
```

### 2) Install dependencies

```bash
python -m pip install -e ".[dev]"
```

If `.[dev]` is not available in your environment, install editable + test deps:

```bash
python -m pip install -e .
python -m pip install pytest
```

### 3) Run tests

```bash
pytest
```

### 4) Multi-version testing with tox

Quivra uses [tox](https://tox.wiki/) for testing across multiple Python versions and running various quality checks.

**List available environments:**
```bash
tox list
```

**Run tests on a specific Python version:**
```bash
tox -e py312      # Test on Python 3.12
tox -e py310      # Test on Python 3.10
```

**Run all default test environments:**
```bash
tox  # Runs py310, py311, py312, py313, py314, type, lint
```

**Run quality checks:**
```bash
tox -e lint       # Run ruff linting and formatting checks
tox -e type       # Run mypy type checks
```

**Run smoke test (requires TestPyPI upload):**
```bash
tox -e smoke-testpypi  # Install from TestPyPI and verify basic functionality
```

**Run a subset of tests:**
```bash
tox -e py312 -- tests/unit/           # Only unit tests
tox -e py312 -- tests/unit/test_config.py  # Specific file
tox -e py312 -- -k "test_basic"       # Tests matching pattern
```

**Clean tox environments:**
```bash
tox clean         # Remove virtual environments
tox clean -e py312  # Remove specific environment
```

**Best Practices:**
- Run `tox -e lint` before committing to catch style issues
- Run `tox -e py312` (or your Python version) to verify your changes work
- Full `tox` run is recommended before opening a PR
- CI runs full tox suite on all PRs

### 5) Run the CLI locally

```bash
# show help
python -m quivra.cli.main --help

# run with config
python -m quivra.cli.main -c examples/basic_config.yaml
```

## Project Layout

- `src/quivra/`: core library + CLI implementation
- `src/metrics/`: built-in metrics
- `tests/`: unit/integration/metrics tests
- `docs/`: project documentation

## Making Changes

### Branch + PR

- Create a feature branch from `main`
- Keep PRs focused (one logical change)
- Add tests for behavior changes

### Style

- Prefer clear, explicit code over cleverness
- Keep public APIs stable unless the change is intentional
- Avoid adding new dependencies unless they’re well-justified

## Reporting Bugs

Please use the GitHub issue templates.

## Security Issues

Please **do not** open public issues for vulnerabilities. See [SECURITY.md](SECURITY.md).
