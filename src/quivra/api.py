"""Quivra Python API - Programmatic access to data validation.

This module provides a clean Python interface for running Quivra validations
programmatically, without needing to invoke the CLI.

Example:
    >>> import quivra
    >>> result = quivra.validate("config.yaml")
    >>> print(f"Passed: {result.passed}")
    >>> print(f"Results: {len(result.results)} metrics evaluated")
    >>> if result.violations:
    ...     print(f"Violations: {len(result.violations)}")
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import polars as pl

from .cli.main import load_configs_from_paths, run_pipeline
from .config import RootConfig
from .errors import ConfigError, ExitCode, QuivraError
from .evaluator import check_thresholds
from .log import logger
from .metric_loader import discover_and_load_all_metrics


@dataclass
class ValidationResult:
    """Result of running Quivra validation.

    Attributes:
        passed: True if all thresholds passed (no violations)
        results: Polars DataFrame with all metric results
        violations: List of threshold violation dictionaries
        exit_code: Exit code (0 = success, non-zero = issues)
        config: The resolved RootConfig that was validated
    """

    passed: bool
    results: pl.DataFrame
    violations: list[dict[str, Any]] = field(default_factory=list)
    exit_code: int = 0
    config: RootConfig | None = None

    def __repr__(self) -> str:
        return (
            f"ValidationResult(passed={self.passed}, "
            f"results={len(self.results)} rows, "
            f"violations={len(self.violations)})"
        )

    def to_dict(self) -> dict[str, Any]:
        """Convert results to a dictionary for serialization."""
        return {
            "passed": self.passed,
            "exit_code": self.exit_code,
            "total_results": len(self.results),
            "violations": self.violations,
            "results": self.results.to_dicts(),
        }

    def to_json(self) -> str:
        """Convert results to JSON string."""
        import json

        data = self.to_dict()
        return json.dumps(data, indent=2, default=str)


def validate(
    config: str | Path | RootConfig,
    validate_config_only: bool = False,
) -> ValidationResult:
    """Run Quivra validation on a configuration.

    This is the main entry point for programmatic access to Quivra.

    Args:
        config: Path to a YAML config file, or a RootConfig object
        validate_config_only: If True, only validate the config without running
            the actual metric evaluation

    Returns:
        ValidationResult containing all metric results and violation information

    Raises:
        ConfigError: If the configuration is invalid
        QuivraError: If an error occurs during validation

    Example:
        >>> result = quivra.validate("config.yaml")
        >>> if not result.passed:
        ...     for v in result.violations:
        ...         print(f"{v['metric']}: {v['value']} violated {v['threshold']}")
    """
    # Discover and load all metrics
    discover_and_load_all_metrics()

    # Load config if path provided
    if isinstance(config, (str, Path)):
        config_path = Path(config)
        cfg = load_configs_from_paths([config_path])
    elif isinstance(config, RootConfig):
        cfg = config
    else:
        raise ConfigError(
            f"config must be a path string, Path, or RootConfig, got {type(config)}"
        )

    # Run the pipeline
    results_df, exit_code = run_pipeline(cfg, validate_only=validate_config_only)

    # Extract violations by checking thresholds on all tasks
    violations = _extract_violations(results_df, cfg)

    # Exit code reflects threshold violations
    passed = exit_code == ExitCode.SUCCESS and len(violations) == 0

    return ValidationResult(
        passed=passed,
        results=results_df,
        violations=violations,
        exit_code=exit_code,
        config=cfg,
    )


def _extract_violations(
    results_df: pl.DataFrame, cfg: RootConfig
) -> list[dict[str, Any]]:
    """Extract threshold violations by checking thresholds for each task."""
    if results_df.is_empty():
        return []

    all_violations: list[dict[str, Any]] = []

    # Convert results to list of dicts for check_thresholds
    results_list = results_df.to_dicts()

    # Check thresholds for each analysis task
    for task in cfg.analysis_tasks or []:
        # Filter results for this task
        task_results = [r for r in results_list if r.get("analysis_task") == task.name]

        if not task_results:
            continue

        # Call check_thresholds with task's threshold configuration
        violations = check_thresholds(
            task_results, task.thresholds, task.column_thresholds
        )

        # Convert ThresholdViolation objects to dicts
        for v in violations:
            all_violations.append(
                {
                    "task": task.name,
                    "metric": v.metric,
                    "column": v.column,
                    "value": v.value,
                    "threshold_type": v.threshold_type,
                    "threshold": v.threshold,
                }
            )

    return all_violations


def validate_config(config: str | Path | RootConfig) -> bool:
    """Validate a configuration without running metrics.

    Args:
        config: Path to a YAML config file, or a RootConfig object

    Returns:
        True if configuration is valid

    Raises:
        ConfigError: If configuration is invalid
    """
    result = validate(config, validate_config_only=True)
    return result.exit_code == 0
