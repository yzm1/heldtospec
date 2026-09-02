from collections.abc import Iterable
from pathlib import Path

from ..config import RootConfig
from ..config.loader import ConfigLoader as InternalConfigLoader
from ..errors import ConfigError


def load_configs_from_paths(paths: Iterable[str | Path]) -> RootConfig:
    """
    Load and merge multiple configuration files using the internal ConfigLoader.

    This properly handles config inheritance (extends) and composition (includes).

    Args:
        paths: Config file paths to load. Strings are accepted as well as
            `Path` objects.

    Returns:
        Merged RootConfig

    Raises:
        ConfigError: If `paths` is empty, is not a sequence of paths, or the
            files are missing or invalid.
    """
    # Both mistakes below used to surface as
    # `AttributeError: 'str' object has no attribute 'resolve'`, raised deep
    # inside config/loader.py, naming neither the argument nor a file:
    #
    #   * passing string paths rather than Path objects - the obvious mistake
    #     for a public function, and free to support since Path(p) is
    #     idempotent;
    #   * passing a bare path instead of a list. A str is iterable, so it was
    #     silently walked character by character, and the first character hit
    #     the same AttributeError.
    if isinstance(paths, (str, Path)):
        raise ConfigError(
            f"load_configs_from_paths() takes a list of paths, not a single "
            f"path. Use [{paths!r}] instead of {paths!r}."
        )

    resolved = [Path(p) for p in paths]
    if not resolved:
        raise ConfigError("No configuration file paths provided.")

    loader = InternalConfigLoader()
    return loader.load_configs(resolved)
