"""CLI subpackage for Quivra."""

from .errors import (
    QuivraUserError,
    format_config_error,
    format_data_error,
    format_metric_error,
    print_error,
    suggest_similar,
)
from .main import load_configs_from_paths, main, run_pipeline
from .output import OutputFormat, output_results

__all__ = [
    "OutputFormat",
    "QuivraUserError",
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
