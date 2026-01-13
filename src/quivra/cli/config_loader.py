from pathlib import Path

from ..config import RootConfig
from ..config.loader import ConfigLoader as InternalConfigLoader
from ..errors import ConfigError


def load_configs_from_paths(paths: list[Path]) -> RootConfig:
    """
    Load and merge multiple configuration files using the internal ConfigLoader.

    This properly handles config inheritance (extends) and composition (includes).

    Args:
        paths: List of config file paths to load

    Returns:
        Merged RootConfig

    Raises:
        ConfigError: If files are missing or invalid
    """
    if not paths:
        raise ConfigError("No configuration file paths provided.")

    loader = InternalConfigLoader()
    return loader.load_configs(paths)
