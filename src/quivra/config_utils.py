import os
import re
from re import Match
from typing import Any

from .errors import ConfigError
from .log import logger


def substitute_env_vars(content: str) -> str:
    """
    Substitutes environment variables in the given string.
    Supports syntax:
      ${VAR_NAME}
      ${VAR_NAME:-default_value}

    Raises:
        ConfigError: If an environment variable is missing and no default is provided.
    """
    # Regex to match ${VAR} or ${VAR:-default}
    # Group 1: VAR_NAME
    # Group 2: default_value (optional)
    pattern = re.compile(r"\$\{([A-Za-z0-9_]+)(?::-(.*?))?\}")

    def replace(match: Match) -> str:
        var_name = match.group(1)
        default_value = match.group(2)  # Can be None

        value = os.environ.get(var_name)

        if value is not None:
            return value

        if default_value is not None:
            logger.debug(f"Env var '{var_name}' not found, using default value.")
            return str(default_value)

        raise ConfigError(f"Missing environment variable: {var_name}")

    return pattern.sub(replace, content)

def parse_metric_spec(spec: Any) -> tuple[str, dict[str, Any]]:
    """Parse a MetricSpec into (metric_name, parameters).
    
    Handles both simple string metrics and parameterized metric dicts/objects.
    
    Args:
        spec: Either a string (simple metric like "row_count") or 
              a ParameterizedMetric object/dict with name and parameters
              
    Returns:
        Tuple of (metric_name, parameters_dict)
        
    Raises:
        ConfigError: If spec format is invalid
        
    Examples:
        >>> parse_metric_spec("row_count")
        ("row_count", {})
        
        >>> parse_metric_spec({"name": "regex_match", "parameters": {"pattern": "^[A-Z]+$"}})
        ("regex_match", {"pattern": "^[A-Z]+$"})
    """
    if isinstance(spec, str):
        # Simple string metric (backward compatible)
        return (spec, {})
    elif hasattr(spec, "name") and hasattr(spec, "parameters"):
        # ParameterizedMetric object (Pydantic model)
        return (spec.name, spec.parameters)
    elif isinstance(spec, dict):
        # Dict representation (during parsing or direct dict input)
        if "name" not in spec:
            raise ConfigError(
                f"Parameterized metric dict must have 'name' field: {spec}"
            )
        return (spec["name"], spec.get("parameters", {}))
    else:
        raise ConfigError(
            f"Invalid metric spec format: {type(spec).__name__}. "
            f"Expected string or dict with 'name' field."
        )


def get_all_metrics_from_task(task: "AnalysisTask") -> list[tuple[str, dict[str, Any]]]:  # noqa: F821
    """Extract all metrics with parameters from an AnalysisTask.
    
    Parses both default_metrics and column_metrics rules to build a complete
    list of all metrics referenced in the task configuration.
    
    Args:
        task: AnalysisTask configuration object
        
    Returns:
        List of (metric_name, parameters_dict) tuples
        
    Example:
        >>> task = AnalysisTask(...)
        >>> get_all_metrics_from_task(task)
        [("row_count", {}), ("regex_match", {"pattern": "^[A-Z]+$"})]
    """
    metrics = []
    
    # Parse default_metrics
    for spec in task.default_metrics:
        metrics.append(parse_metric_spec(spec))
    
    # Parse column_metrics
    for rule in task.column_metrics:
        for spec in rule.metrics:
            metrics.append(parse_metric_spec(spec))
    
    return metrics