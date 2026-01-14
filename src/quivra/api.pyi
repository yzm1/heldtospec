"""Type stubs for quivra.api module."""

from pathlib import Path
from typing import Any

import polars as pl

from .config import RootConfig

class ValidationResult:
    """Result of running Quivra validation."""

    passed: bool
    results: pl.DataFrame
    violations: list[dict[str, Any]]
    exit_code: int
    config: RootConfig | None

    def __init__(
        self,
        passed: bool,
        results: pl.DataFrame,
        violations: list[dict[str, Any]] = ...,
        exit_code: int = ...,
        config: RootConfig | None = ...,
    ) -> None: ...
    def __repr__(self) -> str: ...
    def to_dict(self) -> dict[str, Any]: ...
    def to_json(self) -> str: ...
    def _repr_html_(self) -> str: ...

def validate(
    config: str | Path | RootConfig,
    validate_config_only: bool = False,
) -> ValidationResult: ...
def validate_config(config: str | Path | RootConfig) -> bool: ...
