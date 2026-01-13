# src/quivra/config/loader.py

from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from ..errors import ConfigError
from ..log import logger
from .models import RootConfig
from .utils import substitute_env_vars
from .versioning import ConfigMigrator


class ConfigLoader:
    """Handles loading, validation, and merging of configuration files."""

    def load_configs(self, paths: list[Path]) -> RootConfig:
        """
        Loads one or more configuration files, processing inheritance,
        substituting environment variables, validating, migrates legacy configs,
        and merging them into a single RootConfig.
        """
        if not paths:
            raise ConfigError("No configuration file paths provided.")

        loaded_cfgs: list[RootConfig] = []
        for p in paths:
            logger.info(f"Loading configuration from: {p}")
            cfg = self._load_recursive(p)
            loaded_cfgs.append(cfg)

        if not loaded_cfgs:
            return RootConfig()

        return (
            RootConfig.merge(*loaded_cfgs) if len(loaded_cfgs) > 1 else loaded_cfgs[0]
        )

    def _load_recursive(
        self, path: Path, ancestors: set[Path] | None = None
    ) -> RootConfig:
        """
        Recursively load a config file, handling 'extends', 'defaults', and 'includes'.

        Supports three inheritance mechanisms:
        - extends: Single parent inheritance (child overrides parent)
        - defaults: Legacy multiple file imports (last wins)
        - includes: Preferred syntax for multiple file composition (last wins)

        Merge order: defaults -> includes -> extends -> current
        Later configs override earlier ones.
        """
        abs_path = path.resolve()
        if ancestors is None:
            ancestors = set()

        if abs_path in ancestors:
            raise ConfigError(
                f"Circular dependency detected: {abs_path} is referenced recursively."
            )

        if not abs_path.is_file():
            raise ConfigError(f"Config file not found: {abs_path}")

        # Add current path to ancestors for next recursion level
        next_ancestors = ancestors | {abs_path}

        try:
            yaml_content = abs_path.read_text(encoding="utf-8")
            if not yaml_content.strip():
                logger.warning(f"Config file {abs_path} is empty.")
                return RootConfig()

            # Substitute environment variables
            yaml_content = substitute_env_vars(yaml_content)

            data = yaml.safe_load(yaml_content)

            if data is None:
                return RootConfig()

            # Extract inheritance fields (and remove them from data so Pydantic doesn't complain)
            extends = data.pop("extends", None)
            defaults = data.pop("defaults", [])
            includes = data.pop("includes", [])

            configs_to_merge = []

            # 1. Load Defaults (Imports) - Legacy support
            # These are loaded as siblings/mixins, typically providing common definitions
            for default_path_str in defaults:
                default_path = (abs_path.parent / default_path_str).resolve()
                configs_to_merge.append(
                    self._load_recursive(default_path, next_ancestors)
                )

            # 2. Load Includes (Composition) - Preferred syntax
            # Similar to defaults, but uses the new 'includes' field
            for include_path_str in includes:
                include_path = (abs_path.parent / include_path_str).resolve()
                configs_to_merge.append(
                    self._load_recursive(include_path, next_ancestors)
                )

            # 3. Load Extended Base
            # This behaves like a parent class
            if extends:
                extends_path = (abs_path.parent / extends).resolve()
                configs_to_merge.append(
                    self._load_recursive(extends_path, next_ancestors)
                )

            # 4. Process Current Config
            # Perform version check and migration on the current file's data
            migrator = ConfigMigrator()
            data = migrator.migrate(data)

            # Validate against Pydantic model
            current_cfg = RootConfig.model_validate(data)
            configs_to_merge.append(current_cfg)

            # 5. Merge All: Defaults -> Includes -> Extends -> Current
            # Later configs override earlier ones in RootConfig.merge
            return RootConfig.merge(*configs_to_merge)

        except (yaml.YAMLError, ValidationError, Exception) as e:
            if isinstance(e, ConfigError):
                raise
            raise ConfigError(
                f"Error loading/validating {path} ({type(e).__name__}): {e}"
            ) from e


def load_configs_from_paths(paths: list[Path]) -> RootConfig:
    """
    Convenience function to load configs using ConfigLoader.
    """
    return ConfigLoader().load_configs(paths)
