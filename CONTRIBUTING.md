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

### 4) Run the CLI locally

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
