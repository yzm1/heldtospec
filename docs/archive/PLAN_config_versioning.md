# Design: Config Schema Versioning

**Status**: Draft  
**Priority**: Should  
**Complexity**: Medium  
**Author**: Quivra Team  
**Created**: 2026-01-05  

---

## 1. Problem Statement

Quivra configs have no version tracking:

1. **Silent breaking changes** - Config format changes break old configs
2. **No migration path** - Users must manually update configs
3. **No deprecation warnings** - Old syntax silently stops working
4. **Version confusion** - Can't tell which Quivra version a config targets
5. **CI/CD brittleness** - Config format changes break pipelines

## 2. Goals

- **G1**: Version all config files with schema version
- **G2**: Detect version mismatches and provide clear errors
- **G3**: Support automatic migration of old configs
- **G4**: Deprecation warnings for old syntax
- **G5**: Validate config against versioned schema

## 3. Non-Goals

- **NG1**: Backward compatibility forever (deprecation is OK)
- **NG2**: Config format conversion (YAML ↔ TOML ↔ JSON)
- **NG3**: GUI config editor

## 4. Technical Design

### 4.1 Versioning Scheme

We'll use semantic versioning for config schemas:

- **Major**: Breaking changes (required field changes, removed features)
- **Minor**: New optional features (additive changes)
- **Patch**: Documentation, clarification (no behavior change)

Current schema version: `1.0.0`

### 4.2 Config File Format

```yaml
# quivra.yaml
version: "1"  # Major version only, minor/patch handled by validation

sources:
  - name: users
    path: data/users.csv

metrics:
  - row_count:
      source: users
      min: 1000
```

### 4.3 Version Compatibility Matrix

| Config Version | Quivra 0.1.x | Quivra 0.2.x | Quivra 1.0.x |
|---------------|--------------|--------------|--------------|
| v1 | ✅ Full | ✅ Full | ✅ Full |
| v2 | ❌ Error | ⚠️ Migrate | ✅ Full |
| (no version) | ⚠️ Assume v1 | ⚠️ Assume v1 | ❌ Required |

### 4.4 Configuration Schema

```yaml
# quivra.yaml
version: "1"  # Required in v1.0+

# Schema validation options
schema:
  strict: true  # Fail on unknown fields
  deprecation_warnings: true  # Warn on deprecated syntax
```

### 4.5 Core Components

#### 4.5.1 SchemaVersion Class

```python
# src/quivra/schema_version.py

from dataclasses import dataclass
from typing import Optional
import re

@dataclass
class SchemaVersion:
    """Represents a config schema version."""
    
    major: int
    minor: int = 0
    patch: int = 0
    
    @classmethod
    def parse(cls, version_str: str) -> "SchemaVersion":
        """Parse version string like '1', '1.0', or '1.0.0'."""
        parts = version_str.split(".")
        return cls(
            major=int(parts[0]),
            minor=int(parts[1]) if len(parts) > 1 else 0,
            patch=int(parts[2]) if len(parts) > 2 else 0,
        )
    
    def __str__(self) -> str:
        return f"{self.major}.{self.minor}.{self.patch}"
    
    def is_compatible_with(self, other: "SchemaVersion") -> bool:
        """Check if this version is compatible with another."""
        return self.major == other.major
    
    def __lt__(self, other: "SchemaVersion") -> bool:
        return (self.major, self.minor, self.patch) < (other.major, other.minor, other.patch)


# Current schema version
CURRENT_SCHEMA_VERSION = SchemaVersion(1, 0, 0)

# Minimum supported version
MINIMUM_SCHEMA_VERSION = SchemaVersion(1, 0, 0)
```

#### 4.5.2 Version Detector

```python
# src/quivra/schema_version.py (continued)

from quivra.errors import ConfigVersionError, DeprecationWarning

class VersionDetector:
    """Detects and validates config version."""
    
    def __init__(self, config: dict):
        self.config = config
    
    def detect_version(self) -> SchemaVersion:
        """Detect or infer config version."""
        version_str = self.config.get("version")
        
        if version_str is None:
            # No version specified - infer from content
            return self._infer_version()
        
        return SchemaVersion.parse(str(version_str))
    
    def _infer_version(self) -> SchemaVersion:
        """Infer version from config structure."""
        # Check for v1-specific patterns
        if "sources" in self.config and "metrics" in self.config:
            return SchemaVersion(1, 0, 0)
        
        # Unknown structure
        raise ConfigVersionError(
            "Cannot infer config version. Please add 'version: 1' to your config."
        )
    
    def validate_version(self) -> list[str]:
        """Validate version and return warnings."""
        warnings = []
        version = self.detect_version()
        
        # Check if version is supported
        if version.major > CURRENT_SCHEMA_VERSION.major:
            raise ConfigVersionError(
                f"Config version {version} requires Quivra {version.major}.x or later. "
                f"Current Quivra supports schema version {CURRENT_SCHEMA_VERSION}."
            )
        
        if version < MINIMUM_SCHEMA_VERSION:
            raise ConfigVersionError(
                f"Config version {version} is no longer supported. "
                f"Minimum supported version is {MINIMUM_SCHEMA_VERSION}. "
                f"Run 'quivra migrate config.yaml' to upgrade."
            )
        
        # Warn about missing explicit version
        if "version" not in self.config:
            warnings.append(
                "Config file missing 'version' field. Assuming version 1. "
                "This will be required in Quivra 1.0."
            )
        
        return warnings
```

#### 4.5.3 Config Migrator

```python
# src/quivra/migrate.py

from typing import Callable, Dict
from quivra.schema_version import SchemaVersion

# Migration registry: (from_version, to_version) -> migration_func
MIGRATIONS: Dict[tuple[int, int], Callable[[dict], dict]] = {}

def register_migration(from_major: int, to_major: int):
    """Decorator to register a migration function."""
    def decorator(func: Callable[[dict], dict]):
        MIGRATIONS[(from_major, to_major)] = func
        return func
    return decorator


@register_migration(0, 1)
def migrate_v0_to_v1(config: dict) -> dict:
    """Migrate from implicit v0 format to v1."""
    new_config = {"version": "1"}
    
    # Example migrations (actual migrations depend on format changes)
    # Rename 'data_sources' to 'sources'
    if "data_sources" in config:
        new_config["sources"] = config.pop("data_sources")
    else:
        new_config["sources"] = config.get("sources", [])
    
    # Rename 'checks' to 'metrics'
    if "checks" in config:
        new_config["metrics"] = config.pop("checks")
    else:
        new_config["metrics"] = config.get("metrics", [])
    
    # Copy other fields
    for key, value in config.items():
        if key not in new_config:
            new_config[key] = value
    
    return new_config


class ConfigMigrator:
    """Migrates configs between schema versions."""
    
    def __init__(self, config: dict):
        self.config = config
    
    def migrate_to_latest(self) -> dict:
        """Migrate config to latest schema version."""
        current = self._get_current_version()
        target = CURRENT_SCHEMA_VERSION.major
        
        migrated = self.config.copy()
        
        for from_v in range(current, target):
            to_v = from_v + 1
            if (from_v, to_v) in MIGRATIONS:
                migrated = MIGRATIONS[(from_v, to_v)](migrated)
        
        return migrated
    
    def _get_current_version(self) -> int:
        """Get current config version (major)."""
        version_str = self.config.get("version", "0")
        return SchemaVersion.parse(str(version_str)).major
```

### 4.6 CLI Integration

```bash
# Validate config version
quivra validate config.yaml
# Output: Config version 1.0.0 is compatible with Quivra 0.2.0

# Migrate old config to latest
quivra migrate config.yaml --output config-v2.yaml

# Migrate in place (with backup)
quivra migrate config.yaml --in-place --backup

# Check if migration is needed
quivra migrate config.yaml --check
# Exit code 0 if up-to-date, 1 if migration available
```

### 4.7 Deprecation Warnings

```python
# src/quivra/deprecation.py

DEPRECATIONS = {
    # (version_deprecated, version_removed, old_key, new_key, message)
    ("1.0", "2.0", "data_sources", "sources", "Use 'sources' instead of 'data_sources'"),
    ("1.0", "2.0", "checks", "metrics", "Use 'metrics' instead of 'checks'"),
}

def check_deprecations(config: dict, warnings: list[str]):
    """Check for deprecated fields and add warnings."""
    for dep_v, rem_v, old_key, new_key, msg in DEPRECATIONS:
        if old_key in config:
            warnings.append(
                f"DEPRECATED: '{old_key}' is deprecated since v{dep_v}, "
                f"will be removed in v{rem_v}. {msg}"
            )
```

### 4.8 JSON Schema Generation

Generate JSON Schema for each version for IDE support:

```python
# src/quivra/schema_version.py

def generate_json_schema(version: SchemaVersion) -> dict:
    """Generate JSON Schema for config validation."""
    return {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "$id": f"https://quivra.dev/schemas/config-v{version.major}.json",
        "title": f"Quivra Config v{version.major}",
        "type": "object",
        "required": ["version", "sources", "metrics"],
        "properties": {
            "version": {
                "type": "string",
                "pattern": f"^{version.major}(\\.\\d+)*$"
            },
            "sources": {"type": "array"},
            "metrics": {"type": "array"},
        }
    }
```

## 5. Implementation Plan

### Phase 1: Version Detection (Must)
1. Create `src/quivra/schema_version.py` with SchemaVersion
2. Implement VersionDetector
3. Add version validation to config loading

### Phase 2: Migration Infrastructure (Should)
4. Create `src/quivra/migrate.py` with migration registry
5. Implement ConfigMigrator
6. Add `quivra migrate` CLI command

### Phase 3: Deprecation Warnings (Should)
7. Create deprecation registry
8. Add deprecation checks to validation
9. Log warnings for deprecated syntax

### Phase 4: Schema Generation (Could)
10. Generate JSON Schema for IDE support
11. Publish schemas to documentation site
12. Add VS Code schema association

## 6. Testing Strategy

### Unit Tests
- Test version parsing
- Test version compatibility checking
- Test migration functions
- Test deprecation detection

### Integration Tests
- Test loading old config versions
- Test migration CLI command
- Test validation with version mismatch

### Upgrade Tests
- Test real-world config migrations
- Test backward compatibility

## 7. Risks & Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| Migration loses comments | Medium | Document limitation, suggest manual review |
| Users ignore deprecation warnings | Low | Make warnings prominent, eventually error |
| Version proliferation | Low | Limit to major versions only |

## 8. Version History

| Version | Quivra Release | Changes |
|---------|----------------|---------|
| v1 | 0.1.0 | Initial schema |
| v2 | 1.0.0 (planned) | TBD |

---

## Tasks

| ID | Task | Complexity | Priority |
|----|------|------------|----------|
| 17.9.1 | Create `src/quivra/schema_version.py` with SchemaVersion | Low | Must |
| 17.9.2 | Implement VersionDetector class | Medium | Must |
| 17.9.3 | Add version validation to config loading | Medium | Must |
| 17.9.4 | Create migration registry pattern | Medium | Should |
| 17.9.5 | Implement ConfigMigrator class | Medium | Should |
| 17.9.6 | Add `quivra migrate` CLI command | Low | Should |
| 17.9.7 | Add `--in-place` and `--backup` flags | Low | Should |
| 17.9.8 | Create deprecation registry | Low | Should |
| 17.9.9 | Add deprecation checks to validation | Low | Should |
| 17.9.10 | Generate JSON Schema for v1 | Medium | Could |
| 17.9.11 | Publish schemas to documentation | Low | Could |
| 17.9.12 | Add VS Code schema association | Low | Could |
| 17.9.13 | Write unit tests for version handling | Medium | Must |
| 17.9.14 | Document config versioning | Low | Should |
