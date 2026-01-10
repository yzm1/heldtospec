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
        Loads one or more configuration files, substitutes environment variables,
        validates them, migrates legacy configs, and merges them into a single RootConfig.
        """
        if not paths:
            raise ConfigError("No configuration file paths provided.")

        loaded_cfgs: list[RootConfig] = []
        for p in paths:
            logger.info(f"Loading configuration from: {p}")
            if not p.is_file():
                raise ConfigError(f"Config file not found: {p}")

            try:
                yaml_content = p.read_text(encoding="utf-8")
                if not yaml_content.strip():
                    logger.warning(f"Config file {p} is empty.")
                    loaded_cfgs.append(RootConfig())
                    continue

                # Substitute environment variables
                yaml_content = substitute_env_vars(yaml_content)

                data = yaml.safe_load(yaml_content)

                if data is not None:
                    # Perform version check and migration
                    migrator = ConfigMigrator()
                    if migrator.needs_migration(data):
                        logger.info(f"Migrating configuration file: {p}")
                        data = migrator.migrate(data)

                # Validate against Pydantic model
                cfg = RootConfig() if data is None else RootConfig.model_validate(data)
                loaded_cfgs.append(cfg)

            except (yaml.YAMLError, ValidationError, Exception) as e:
                # If specific ConfigError, re-raise it? Or wrap everything?
                if isinstance(e, ConfigError):
                    raise
                raise ConfigError(
                    f"Error loading/validating {p} ({type(e).__name__}): {e}"
                ) from e

        if not loaded_cfgs:
            return RootConfig()

        return (
            RootConfig.merge(*loaded_cfgs) if len(loaded_cfgs) > 1 else loaded_cfgs[0]
        )


def load_configs_from_paths(paths: list[Path]) -> RootConfig:
    """
    Convenience function to load configs using ConfigLoader.
    """
    return ConfigLoader().load_configs(paths)
