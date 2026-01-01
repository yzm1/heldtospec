import os
import re
from re import Match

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
