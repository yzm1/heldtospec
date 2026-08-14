# src/quivra/config/loader.py

from pathlib import Path
from typing import Any, get_args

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
            if isinstance(e, ValidationError):
                raise ConfigError(_format_validation_error(path, e)) from e
            raise ConfigError(
                f"Error loading/validating {path} ({type(e).__name__}): {e}"
            ) from e


def _format_validation_error(path: Path, exc: ValidationError) -> str:
    """Render a Pydantic ValidationError with a 'did you mean?' for typos.

    Unknown keys are rejected rather than silently dropped (every config model
    sets extra="forbid"), which only helps if the message says what the valid
    key was - a bare "extra_forbidden" leaves the user hunting.
    """
    from ..cli.errors import suggest_similar

    lines: list[str] = []
    for err in exc.errors():
        loc = ".".join(str(p) for p in err["loc"])
        if err["type"] == "extra_forbidden":
            bad_key = str(err["loc"][-1]) if err["loc"] else "?"
            # Resolve the model that rejected the key so we can list its fields.
            model = getattr(exc, "title", None)
            valid = _valid_fields_for(exc, err["loc"])
            hint = suggest_similar(bad_key, valid) if valid else None
            msg = f"  {loc}: unknown option '{bad_key}'"
            if hint:
                msg += f" - did you mean '{hint}'?"
            elif valid:
                msg += f" (valid here: {', '.join(sorted(valid)[:8])})"
            if model:
                msg += ""
            lines.append(msg)
        else:
            lines.append(f"  {loc}: {err['msg']}")
    detail = "\n".join(lines)
    return f"Invalid configuration in {path}:\n{detail}"


def _valid_fields_for(exc: ValidationError, loc: tuple) -> list[str]:
    """Best-effort lookup of the field names valid at the given error location."""
    from .models import RootConfig

    model: Any = RootConfig
    for part in loc[:-1]:
        fields = getattr(model, "model_fields", None)
        if not fields:
            return []
        if isinstance(part, int):
            continue  # list index - stay on the same model
        field = fields.get(str(part)) or _field_by_alias(fields, str(part))
        if field is None:
            return []
        model = _unwrap_model(field.annotation)
        if model is None:
            return []
    fields = getattr(model, "model_fields", None)
    return list(fields.keys()) if fields else []


def _field_by_alias(fields: dict, name: str) -> Any:
    """Find a field by its YAML alias (e.g. 'validate' -> analysis_tasks)."""
    from pydantic import AliasChoices

    for field in fields.values():
        alias = getattr(field, "validation_alias", None)
        if alias is None:
            continue
        if isinstance(alias, AliasChoices):
            if name in [str(c) for c in alias.choices]:
                return field
        elif str(alias) == name:
            return field
    return None


def _unwrap_model(annotation: Any) -> Any:
    """Pull a BaseModel out of Optional[...] / list[...] / unions."""
    from pydantic import BaseModel

    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return annotation
    for arg in get_args(annotation) or ():
        found = _unwrap_model(arg)
        if found is not None:
            return found
    return None


def load_configs_from_paths(paths: list[Path]) -> RootConfig:
    """
    Convenience function to load configs using ConfigLoader.
    """
    return ConfigLoader().load_configs(paths)
