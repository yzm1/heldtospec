# Development Guide

This guide covers setting up a development environment for contributing to Quivra.

## Prerequisites

- **Python 3.10+** (3.12 recommended)
- **Git** for version control
- **Make** (optional, for convenience targets)

## Quick Setup

```bash
# Clone the repository
git clone https://github.com/yzm1/quivra.git
cd quivra

# Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate

# Install in editable mode with dev dependencies
pip install -e ".[dev]"
```

## Development Workflow

### Running Tests

```bash
# Run all tests
pytest

# Run tests with coverage
pytest --cov=src/quivra --cov-report=term-missing

# Run specific test file
pytest tests/unit/test_config.py

# Run tests matching a pattern
pytest -k "test_metric"

# Run with verbose output
pytest -v
```

### Linting and Formatting

```bash
# Check code style (ruff)
ruff check src/ tests/

# Auto-fix linting issues
ruff check --fix src/ tests/

# Format code
ruff format src/ tests/

# Type checking (mypy)
mypy src/quivra/
```

### Using the Makefile

If you have Make installed:

```bash
make install-dev  # Install with dev dependencies
make test         # Run tests
make lint         # Run linting
make format       # Format code
make check        # Run all checks (lint + type + test)
```

## Project Structure

```
quivra/
├── src/
│   ├── quivra/          # Main package
│   │   ├── cli/         # CLI commands and utilities
│   │   ├── builder/     # Interactive config builder
│   │   ├── validation/  # Validation result models
│   │   └── ...
│   └── metrics/         # Built-in metrics
│       ├── ml/          # ML-based metrics (optional)
│       ├── llm/         # LLM-based metrics (optional)
│       └── ...
├── tests/
│   ├── unit/            # Unit tests
│   ├── integration/     # Integration tests
│   └── data/            # Test data files
├── docs/                # Documentation
└── examples/            # Example configs and data
```

## Key Concepts

### Metrics

Metrics are functions that analyze data and return results. Register custom metrics:

```python
from quivra import register, MetricResult

@register("my_custom_metric")
def my_metric(df, column=None, **kwargs) -> MetricResult:
    value = df.height
    return MetricResult(value=value, passed=value > 0)
```

### View Strategies (Scopes)

View strategies determine how data is sliced for metric evaluation:

- `global` - Entire dataset as one slice
- `column_global` - Each column individually
- `grouped` - Rows grouped by specified columns
- `row_iterative` - Each row individually

### Configuration

Configs are YAML files defining data sources and analysis tasks. See [CONFIG_REFERENCE.md](CONFIG_REFERENCE.md) for full schema.

## Running the CLI During Development

```bash
# Run from source
python -m quivra.cli run examples/basic_config.yaml

# Or use the installed entry point
quivra -c examples/basic_config.yaml

# With debug output
quivra -v run examples/basic_config.yaml

# Maximum verbosity
quivra -vvv run examples/basic_config.yaml
```

## Adding a New Metric

1. Create a file in `src/quivra/metrics/` (e.g., `my_metrics.py`)
2. Use the `@register` decorator
3. Add tests in `tests/metrics/`
4. Document in `docs/METRICS.md`

Example:

```python
# src/quivra/metrics/my_metrics.py
from quivra import register, MetricResult

@register(description="Age of the newest timestamp in hours")
def data_freshness(df, timestamp_column: str, **kwargs):
    """Return the age of the newest timestamp for use with a max threshold."""
    import polars as pl
    from datetime import datetime

    latest = df.select(pl.col(timestamp_column).max()).collect().item()
    if latest is None:
        return MetricResult(value=None, error="No timestamps found")

    age_hours = (datetime.now(tz=latest.tzinfo) - latest).total_seconds() / 3600
    return MetricResult(
        value=age_hours,
        details={"latest": latest.isoformat()},
    )
```

## Testing Guidelines

- Place unit tests in `tests/unit/`
- Place integration tests in `tests/integration/`
- Use fixtures from `tests/conftest.py`
- Name test files `test_*.py`
- Name test functions `test_*`

### Common Test Fixtures

```python
def test_with_sample_data(sample_csv_df):
    """sample_csv_df provides a standard test DataFrame."""
    assert sample_csv_df.height > 0

def test_with_temp_config(temp_config_file):
    """temp_config_file is a factory for creating temp configs."""
    path = temp_config_file("test.yaml", "data_sources: []")
    assert path.exists()
```

## Debugging

### Enable Debug Logging

```bash
quivra -v run config.yaml      # DEBUG level for quivra
quivra -vv run config.yaml     # DEBUG level for all libraries
quivra -vvv run config.yaml    # Full tracebacks with locals
```

### Common Issues

1. **Import errors**: Ensure `pip install -e .` was run
2. **Test failures**: Check if sample data files exist
3. **Type errors**: Run `mypy src/quivra/` to see type issues

## Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/my-feature`)
3. Make changes with tests
4. Run `make check` (or manually: lint + test)
5. Commit with descriptive messages
6. Push and create a Pull Request

### Commit Message Format

```
type: short description

- Bullet points for details
- Reference issue numbers with #123
```

Types: `feat`, `fix`, `docs`, `test`, `refactor`, `chore`

## Release Process

1. Update version in `pyproject.toml`
2. Update `CHANGELOG.md`
3. Build and inspect the distributions: `python -m build` and
   `python -m twine check dist/*`
4. Publish the distributions with the repository owner's configured package
   index credentials
5. Create and push the matching tag: `git tag v0.x.0` followed by
   `git push origin v0.x.0`

## Getting Help

- Check existing [issues](https://github.com/yzm1/quivra/issues)
- Review the [documentation overview](index.md)
- Run `quivra --help` for CLI reference
