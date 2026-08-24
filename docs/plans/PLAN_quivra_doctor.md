# Plan: Implement `quivra doctor` command

**Task ID**: 21.6.3
**Feature**: Diagnostic Tool
**Status**: In Progress

## Objective

Implement a `doctor` command for the Quivra CLI that diagnoses setup issues, checks dependencies, environment variables, and configuration validity. This helps users troubleshoot their environment.

## Requirements

The `quivra doctor` command should check and report on:
1.  **System Info**: OS, Python version, Quivra version.
2.  **Core Dependencies**: Polars, Pydantic, etc. versions.
3.  **Optional Dependencies**: Check which extra groups (xml, excel, db, etc.) are installed.
4.  **Environment Variables**: List relevant `QUIVRA_*` env vars (masking secrets).
5.  **Configuration**: If a config file is present (or passed via `--config`), validate it and report issues.

## Implementation Details

### 1. `src/quivra/cli/doctor.py`

Create a new module `src/quivra/cli/doctor.py`.

```python
import sys
import platform
import importlib.util
import os
from typing import List, Tuple

from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from .. import __version__
from ..config.loader import load_config
from ..features import (
    FEATURES,
    FeatureFlag,
)  # Assuming a feature flag system exists or we create a simple check


def check_package(package_name: str) -> Tuple[bool, str]:
    """Check if a package is installed and return version."""
    ...


def check_optional_dependencies() -> List[Tuple[str, bool, str]]:
    """Check optional dependencies defined in pyproject.toml."""
    # We might need to hardcode the list or parse pyproject.toml if available
    # For now, we can maintain a list of known optional extras.
    ...


def check_environment_variables() -> List[Tuple[str, str]]:
    """List QUIVRA_* env vars."""
    ...


def run_doctor(config_path: str | None = None):
    """Main entry point for doctor command."""
    console = Console()
    ...
```

### 2. Integration with `src/quivra/cli/main.py`

Register the `doctor` subcommand in the main CLI entry point.

```python
# src/quivra/cli/main.py


@cli.command()
def doctor(
    config: Optional[str] = typer.Option(
        None, "--config", "-c", help="Path to config file to validate"
    ),
):
    """Diagnose setup issues and environment configuration."""
    from .doctor import run_doctor

    run_doctor(config)
```

## `check_dependencies` Logic

We should check for:
- `polars`
- `pydantic`
- `pyyaml`
- `fsspec`

Optional:
- `openpyxl` (excel)
- `lxml` (xml)
- `connectorx` (db)
- `duckdb`
- `deltalake` (delta)
- `pyiceberg` (iceberg)

## Task 21.6.6: `--quiet` Mode

Add a `--quiet` / `-q` flag to the main CLI.
This should suppress:
- Progress bars (Rich)
- Info logs (set log level to WARNING or ERROR)
- Result tables (maybe? Or maybe just suppress metadata/headers)

Usually `--quiet` implies "only output essential information/errors". If it's a validation run, it might mean "only print violations".

Implementation:
1.  Update `src/quivra/cli/main.py` to accept `--quiet`.
2.  Propagate this state to `configure_logging`.
3.  Propagate this state to `RichProgressAdapter` (disable it).

## detailed plan for `doctor.py`

```python
import importlib.metadata
import os
import platform
import sys
from typing import Any

from rich.console import Console
from rich.table import Table
from rich.text import Text

from quivra import __version__


def get_installed_version(package: str) -> str | None:
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return None


def check_dependencies(console: Console):
    table = Table(title="Dependencies")
    table.add_column("Package", style="cyan")
    table.add_column("Required", style="magenta")
    table.add_column("Installed", style="green")
    table.add_column("Status", justify="center")

    core = [
        ("polars", True),
        ("pydantic", True),
        ("fsspec", True),
        ("rich", True),
        ("yaml", True),  # pyyaml
    ]

    optional = [
        ("openpyxl", False),
        ("lxml", False),
        ("connectorx", False),
        ("duckdb", False),
        ("deltalake", False),
        ("pyiceberg", False),
        ("ijson", False),
    ]

    for pkg, required in core + optional:
        installed_ver = get_installed_version(pkg)
        if pkg == "yaml":
            installed_ver = get_installed_version("PyYAML")

        status = "✅" if installed_ver else ("❌" if required else "⚪")
        if not installed_ver:
            installed_ver = "Not installed"

        table.add_row(pkg, "Yes" if required else "No", installed_ver, status)

    console.print(table)


def run_doctor(config_path: str | None = None):
    console = Console()
    console.print(f"Quivra Doctor (v{__version__})", style="bold blue")
    console.print(
        f"Python: {sys.version.split()[0]} ({platform.system()})", style="dim"
    )
    console.print()

    check_dependencies(console)
    # ... checks for env vars and config
```

## Risks

-   Import overhead: `doctor` imports might be slow if we import everything. We should use `importlib.metadata`.
-   Config validation might fail if plugins are missing. `doctor` should highlight this connection.

## Verification

-   Run `quivra doctor` and verify output.
-   Run `quivra doctor --config examples/ex_basic.yaml`.
-   Verify `--quiet` suppresses output in `quivra validate`.
