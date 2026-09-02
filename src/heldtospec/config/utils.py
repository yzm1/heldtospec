import re
from re import Match
from typing import TYPE_CHECKING, Any

from ..errors import ConfigError
from ..log import logger
from .providers import ProviderRegistry, get_default_registry

if TYPE_CHECKING:
    from .models import AnalysisTask


def substitute_env_vars(
    content: str,
    registry: ProviderRegistry | None = None,
) -> str:
    """
    Substitutes configuration variables in the given string.

    Uses a pluggable provider registry for lookups, enabling resolution from:
    - Environment variables (default)
    - Secrets managers (Vault, AWS, Azure) via custom providers
    - Custom user-defined providers

    Supports syntax:
      ${VAR_NAME}                  - required; raises if unresolved
      ${VAR_NAME:-default_value}   - falls back to the default when the
                                     variable is unset **or empty**, matching
                                     the shell operator this borrows

    Substitution is single-pass: a resolved value containing `${...}` is left
    alone rather than expanded again, so a variable cannot introduce another
    lookup.

    Args:
        content: String containing ${VAR_NAME} placeholders
        registry: Optional ProviderRegistry instance. If None, uses the
                  global default registry (which includes EnvVarProvider).

    Returns:
        String with all placeholders resolved.

    Raises:
        ConfigError: If a variable is missing and no default is provided.

    Example:
        # Basic usage (uses environment variables)
        result = substitute_env_vars("host: ${DB_HOST:-localhost}")

        # With custom provider registry
        registry = ProviderRegistry()
        registry.register(VaultProvider(), priority=10)
        result = substitute_env_vars("secret: ${API_KEY}", registry=registry)
    """
    if registry is None:
        registry = get_default_registry()
    # Regex to match ${VAR} or ${VAR:-default}
    # Group 1: VAR_NAME
    # Group 2: default_value (optional)
    pattern = re.compile(r"\$\{([A-Za-z0-9_]+)(?::-(.*?))?\}")

    def replace(match: Match[str]) -> str:
        var_name = match.group(1)
        default_value = match.group(2)  # Can be None

        # Use provider registry instead of direct os.environ access
        value = registry.get(var_name)

        # `:-` is borrowed from the shell, where it means "unset **or empty**".
        # This used to mean "unset" only, so a variable set to the empty string
        # beat its own default:
        #
        #   DATA_PATH unset          -> path = '/data/real.csv'
        #   DATA_PATH set to empty   -> path = ''
        #   DATA_PATH set            -> path = '/data/real.csv'
        #
        # against bash, which gives 'fallback' for both unset and empty. CI
        # systems routinely export a declared-but-unpopulated variable as the
        # empty string, so the default was skipped exactly when it was needed,
        # and the run died with "Path is not a file: ." - naming a path the
        # user never wrote.
        #
        # The plain `${VAR}` form is unchanged: with no default to fall back
        # to, an empty value is still an empty value.
        if value is not None and (value != "" or default_value is None):
            return value

        if default_value is not None:
            logger.debug(f"Config '{var_name}' not found, using default value.")
            return str(default_value)

        raise ConfigError(f"Missing configuration: {var_name}")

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
        ('row_count', {})

        >>> spec = {"name": "regex_match", "parameters": {"pattern": "^[A-Z]+$"}}
        >>> parse_metric_spec(spec)
        ('regex_match', {'pattern': '^[A-Z]+$'})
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
        >>> from heldtospec.config.models import AnalysisTask
        >>> task = AnalysisTask(
        ...     name="quality",
        ...     dataset="people",
        ...     scope="table",
        ...     default_metrics=[
        ...         "row_count",
        ...         {"name": "regex_match", "parameters": {"pattern": "^[A-Z]+$"}},
        ...     ],
        ... )
        >>> get_all_metrics_from_task(task)
        [('row_count', {}), ('regex_match', {'pattern': '^[A-Z]+$'})]
    """
    # Parse default_metrics
    metrics = [parse_metric_spec(spec) for spec in task.default_metrics]

    # Parse column_metrics
    metrics.extend(
        parse_metric_spec(spec) for rule in task.column_metrics for spec in rule.metrics
    )

    return metrics
