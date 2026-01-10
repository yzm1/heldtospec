from pathlib import Path

import yaml
from pydantic import ValidationError as PydanticValidationError

from ..config import RootConfig
from ..config.utils import substitute_env_vars
from ..config.versioning import ConfigMigrator
from ..errors import ConfigError
from ..log import logger


def load_configs_from_paths(paths: list[Path]) -> RootConfig:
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

                # Check current version
                try:
                    current_version = migrator.detect_version(data)
                    target_version = migrator.target_version

                    if current_version != target_version:
                        logger.info(
                            f"Config '{p}' version {current_version} differs from target {target_version}. Attempting migration..."
                        )
                        data = migrator.migrate(data)
                        logger.info(
                            f"Successfully migrated config '{p}' to version {target_version}"
                        )
                except Exception as e:
                    # Log but try to continue loading - validation will fail if critical
                    logger.warning(f"Migration check/execution failed for {p}: {e}")

            loaded_cfgs.append(
                RootConfig() if data is None else RootConfig.model_validate(data)
            )
        except (yaml.YAMLError, PydanticValidationError, Exception) as e:
            raise ConfigError(
                f"Error loading/validating {p} ({type(e).__name__}): {e}"
            ) from e
    if not loaded_cfgs:
        return RootConfig()
    return RootConfig.merge(*loaded_cfgs) if len(loaded_cfgs) > 1 else loaded_cfgs[0]
