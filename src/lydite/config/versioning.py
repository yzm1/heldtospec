import copy
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from ..errors import ConfigError

logger = logging.getLogger(__name__)

# --- 1. Version Definition ---


@dataclass(frozen=True, order=True)
class SchemaVersion:
    """Represents a configuration schema version."""

    major: int
    minor: int = 0
    patch: int = 0

    def __str__(self) -> str:
        return f"v{self.major}.{self.minor}"

    @classmethod
    def from_string(cls, v_str: str) -> "SchemaVersion":
        """Parses a version string like 'v1.0' or '1'."""
        s = v_str.lower().lstrip("v")
        parts = s.split(".")
        try:
            major = int(parts[0])
            minor = int(parts[1]) if len(parts) > 1 else 0
            patch = int(parts[2]) if len(parts) > 2 else 0
            return cls(major, minor, patch)
        except ValueError as e:
            raise ConfigError(f"Invalid version string: '{v_str}'") from e


# --- 2. Migration Definition ---


class Migration(ABC):
    """Abstract base class for configuration migrations."""

    source_version: SchemaVersion
    target_version: SchemaVersion
    description: str

    @abstractmethod
    def apply(self, data: dict[str, Any]) -> dict[str, Any]:
        """Apply transformation to the raw configuration dictionary."""
        pass


# --- 3. Available Migrations ---

ALL_MIGRATIONS: list[type[Migration]] = []


def register_migration(cls: type[Migration]) -> type[Migration]:
    ALL_MIGRATIONS.append(cls)
    return cls


@register_migration
class MigrationV0_1ToV0_2(Migration):
    # `target_version` must be the version `apply()` actually produces. It said
    # 0.3 while `apply()` stamps "0.2", and the engine trusts the declaration:
    # after this migration it set current_v = 0.3 and stopped, believing the
    # data had been through every step up to 0.3.
    #
    # Today the map holds only this one migration, so nothing is skipped and
    # the damage is confined to a self-contradictory log line. The moment a
    # 0.2 -> 0.3 migration is added it silently drops a step - demonstrated by
    # registering one and watching a legacy config miss it while a config
    # already stamped 0.2 receives it:
    #
    #   config stamped 0.2  -> migrations applied: ['0.2->0.3'] | version: 0.3
    #   legacy 0.1 config   -> migrations applied: []           | version: 0.2
    #
    # The class name, the description, the tests and `apply()` all say 0.2.
    source_version = SchemaVersion(0, 1)
    target_version = SchemaVersion(0, 2)
    description = "Normalization to v0.2"

    def apply(self, data: dict[str, Any]) -> dict[str, Any]:
        """Migrates legacy flat config to v0.2 structure."""
        if "version" not in data:
            data["version"] = "0.2"

        # If data has root-level 'metrics' or 'data', wrap them in a task
        if "metrics" in data or "data" in data or "checks" in data:
            # Check if already in new format to avoid double-wrapping (though heuristics should catch this)
            if "analysis_tasks" in data or "validate" in data:
                # Already reasonably structured, maybe just rename keys or add version
                return data

            # Construct a default task
            task: dict[str, Any] = {}
            checks: list[str | dict[str, Any]] = []

            if "metrics" in data:
                # Old metrics: { my_metric: ... } -> New: list of metrics
                metrics_raw = data.pop("metrics")
                if isinstance(metrics_raw, dict):
                    for alias, spec in metrics_raw.items():
                        if isinstance(spec, dict):
                            # legacy: type: "row_count"
                            m_name = spec.get("type", alias)
                            m_params = spec.get("params", {})
                            # Also handle 'column' if it existed at this level?
                            checks.append({"name": m_name, "parameters": m_params})
                        elif isinstance(spec, str):
                            checks.append(spec)
                elif isinstance(metrics_raw, list):
                    checks.extend(metrics_raw)

            if "checks" in data:
                c = data.pop("checks")
                if isinstance(c, list):
                    checks.extend(c)

            if checks:
                task["checks"] = checks

            source_name = "default_source"
            if "data" in data:
                source_data = data.pop("data")
                # Move to data_sources with properly nested 'files'
                ds_name = source_name
                ds_path = "data.csv"  # default fallback

                if isinstance(source_data, dict):
                    if "source" in source_data:
                        ds_path = source_data["source"]
                    # If legacy had 'type', assume it applies to the file
                    # If legacy had additional fields, where do they go?
                    pass

                # Construct FileSource
                file_source = {"alias": "main", "path": ds_path}

                ds = {"name": ds_name, "files": [file_source]}

                data.setdefault("data_sources", []).append(ds)

            task["name"] = "default_legacy_task"
            task["dataset"] = source_name
            task["scope"] = "table"  # Default scope needed for AnalysisTask

            data.setdefault("analysis_tasks", []).append(task)

        return data


# --- 4. Migrator Engine ---

#: The schema version this library targets. `ConfigMigrator` migrates up to
#: this version, and it is what a migrated config is stamped with.
CURRENT_CONFIG_VERSION = SchemaVersion(0, 2)


class ConfigMigrator:
    """Handles detection and migration of config versions."""

    def __init__(self, target_version: SchemaVersion | None = None):
        if target_version is None:
            # Was a hardcoded 0.3, which disagreed with CURRENT_CONFIG_VERSION
            # at the bottom of this module and with every stamped config. The
            # result was that `--migrate-config` on an up-to-date file reported
            # "Migrating ok.yaml from v0.2 to v0.3", took a backup and rewrote
            # it - every single run - instead of "already at version".
            target_version = CURRENT_CONFIG_VERSION
        self.target_version = target_version
        self._migrations_map: dict[SchemaVersion, Migration] = {}
        self._build_migration_map()

    def _build_migration_map(self) -> None:
        # Build strict graph: source -> migration
        # This simple implementation assumes a linear path v1 -> v2 -> v3
        for m_cls in ALL_MIGRATIONS:
            m = m_cls()
            if m.source_version in self._migrations_map:
                logger.warning(
                    f"Duplicate migration source {m.source_version} found. Overwriting."
                )
            self._migrations_map[m.source_version] = m

    #: Top-level keys that only exist in the current schema. A config using any
    #: of them is current, whatever it does or does not declare.
    _CURRENT_SCHEMA_KEYS = frozenset(
        {"sources", "datasets", "data_sources", "validate", "analysis_tasks"}
    )

    def detect_version(self, data: dict[str, Any]) -> SchemaVersion:
        """Detect the version from an explicit field, or infer it."""
        # 1. Explicit
        if "version" in data:
            return SchemaVersion.from_string(str(data["version"]))

        # 2. Inferred. Every unversioned config used to be called v0.1, so each
        # load of a perfectly modern file announced
        #
        #   INFO Migrating config from v0.1 to v0.2...
        #   INFO Applying migration: Normalization to v0.2 (v0.1 -> v0.2)
        #
        # and then migrated nothing, because the migration no-ops on a config
        # that already has `analysis_tasks`/`validate`. Claiming work that did
        # not happen is its own kind of wrong, and it buried the message in the
        # cases where a migration really did run.
        #
        # A legacy config is recognised by its own shape - top-level `data`,
        # `metrics` or `checks` - so anything carrying a current top-level key
        # is current.
        if self._CURRENT_SCHEMA_KEYS.intersection(data):
            return CURRENT_CONFIG_VERSION

        return SchemaVersion(0, 1)

    def migrate(self, data: dict[str, Any], dry_run: bool = False) -> dict[str, Any]:
        """Migrate configuration to the target version."""
        current_v = self.detect_version(data)

        if current_v == self.target_version:
            return data

        if current_v > self.target_version:
            logger.warning(
                f"Config version {current_v} is newer than supported {self.target_version}. "
                "Proceeding without migration (might fail)."
            )
            return data

        logger.info(f"Migrating config from {current_v} to {self.target_version}...")

        # Always work on a deep copy: migrations mutate nested structures, and
        # the caller's dict must survive a dry run intact.
        migrated_data = copy.deepcopy(data)

        # Apply chain
        steps = 0
        max_steps = 100  # Prevent infinite loops

        applied = 0
        while current_v < self.target_version:
            steps += 1
            if steps > max_steps:
                raise ConfigError("Migration failed: Infinite loop or path too long.")

            migration = self._migrations_map.get(current_v)
            if not migration:
                # No direct path. If we assumed 0.1 and target is 0.2 but no migration defined,
                # maybe 0.1 IS compatible with 0.2?
                # Or maybe we just warn.
                logger.debug(
                    f"No migration defined from {current_v}. Assuming compatible."
                )
                break

            logger.info(
                f"Applying migration: {migration.description} ({migration.source_version} -> {migration.target_version})"
            )
            if not dry_run:
                migrated_data = migration.apply(migrated_data)
                applied += 1

            current_v = migration.target_version

        # Stamp the version actually reached. The loop tracked it in
        # `current_v` and never wrote it back, and `apply()` only sets the key
        # when it is absent -- so a config declaring `version: "0.1"`, exactly
        # the input this migration exists for, came out still declaring 0.1.
        # The file then misreported itself: `detect_version` on the output
        # returned the pre-migration value, so every later load migrated it
        # again from scratch.
        #
        # `str(SchemaVersion)` renders "v0.2"; the config field carries no `v`.
        if applied:
            migrated_data["version"] = f"{current_v.major}.{current_v.minor}"

        return migrated_data
