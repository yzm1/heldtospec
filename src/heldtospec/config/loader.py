# src/heldtospec/config/loader.py

import re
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

            # Parse first, substitute second.
            #
            # Substituting into the raw text meant an environment variable's
            # value became YAML *structure*, not a value. With
            #
            #   files:
            #     - alias: main
            #       path: ${DATA_PATH}
            #
            # and DATA_PATH set to
            #   "/data/real.csv\n      - alias: extra\n        path: /data/secret.csv"
            # the config silently loaded two files:
            #
            #   source 'main_source' now has 2 file(s):
            #      alias='main'  path=/tmp/.../real.csv
            #      alias='extra' path=/tmp/.../secret.csv
            #
            # Only `extra="forbid"` was catching the clumsier payloads, and
            # that is an accident, not a defence. Walking the parsed structure
            # confines each value to the slot it was written in.
            yaml_content, placeholders = _tokenize_placeholders(yaml_content)

            data = yaml.safe_load(yaml_content)

            if data is None:
                return RootConfig()

            data = _substitute_in_structure(data, placeholders)

            # A YAML root that is not a mapping used to reach `data.pop` and
            # surface as Python internals:
            #
            #   Error loading/validating list.yaml (TypeError):
            #     pop expected at most 1 argument, got 2
            #
            # The user's actual mistake - a top-level list, usually one
            # indentation level too few - was nowhere in that sentence.
            if not isinstance(data, dict):
                raise ConfigError(
                    f"Invalid configuration in {path}: the top level of a "
                    f"config file must be a mapping of options "
                    f"(sources, validate, ...), but this file's top level is "
                    f"a {type(data).__name__}."
                )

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


#: Matches the placeholder syntax `substitute_env_vars` understands:
#: `${VAR}` and `${VAR:-default}`.
_PLACEHOLDER_RE = re.compile(r"\$\{[A-Za-z0-9_]+(?::-.*?)?\}")


def _tokenize_placeholders(content: str) -> tuple[str, dict[str, str]]:
    """Swap every `${...}` for a bare-word token before the YAML is parsed.

    Substitution has to happen *after* parsing, or a variable's value becomes
    YAML structure (see `_load_recursive`). But `${VAR}` is not always valid
    YAML on its own: in flow style it is a syntax error, because `{` opens a
    nested mapping::

        files: [{alias: main, path: ${DATA_PATH}}]
        yaml.parser.ParserError: while parsing a flow mapping
          expected ',' or '}', but got '{'

    Text substitution used to hide that by running first. So the placeholders
    are replaced with plain identifiers, which parse anywhere, and restored on
    the parsed leaves. Existing configs keep working in both YAML styles, and
    a value still cannot escape its slot.
    """
    prefix = "__HELDTOSPEC_SUBST_"
    # Vanishingly unlikely, but a config that already contains the prefix would
    # otherwise have its own text rewritten.
    while prefix in content:
        prefix = "_" + prefix

    placeholders: dict[str, str] = {}

    def _replace(match: re.Match[str]) -> str:
        token = f"{prefix}{len(placeholders)}__"
        placeholders[token] = match.group(0)
        return token

    return _PLACEHOLDER_RE.sub(_replace, content), placeholders


def _substitute_in_structure(data: Any, placeholders: dict[str, str]) -> Any:
    """Restore and resolve placeholders inside an already-parsed config.

    Applied to string leaves and mapping keys only, so a variable's value can
    never introduce keys, list entries, anchors or nesting - it fills the one
    slot the config author wrote it in. Non-strings are returned untouched.
    """
    if not placeholders:
        return data

    def _resolve(text: str) -> str:
        for token, original in placeholders.items():
            if token in text:
                text = text.replace(token, original)
        return substitute_env_vars(text) if _PLACEHOLDER_RE.search(text) else text

    if isinstance(data, str):
        return _resolve(data)
    if isinstance(data, list):
        return [_substitute_in_structure(item, placeholders) for item in data]
    if isinstance(data, dict):
        return {
            (_resolve(k) if isinstance(k, str) else k): _substitute_in_structure(
                v, placeholders
            )
            for k, v in data.items()
        }
    return data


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
