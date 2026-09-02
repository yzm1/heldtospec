"""CLI subpackage for HeldToSpec."""

from .config_loader import load_configs_from_paths
from .errors import (
    HeldToSpecUserError,
    format_config_error,
    format_data_error,
    format_metric_error,
    print_error,
    suggest_similar,
)
from .main import main
from .output import OutputFormat, output_results
from .runner import run_pipeline

__all__ = [
    "OutputFormat",
    "HeldToSpecUserError",
    "format_config_error",
    "format_data_error",
    "format_metric_error",
    "load_configs_from_paths",
    "main",
    "output_results",
    "print_error",
    "run_pipeline",
    "suggest_similar",
]
