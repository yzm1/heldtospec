# API Versioning Strategy

This document describes Quivra's approach to versioning across configuration schemas, Python APIs, and CLI interfaces.

## Overview

Quivra uses [Semantic Versioning 2.0](https://semver.org/) for the package version (`quivra.__version__`) with the format `MAJOR.MINOR.PATCH`:

- **MAJOR**: Breaking changes to public APIs or configuration schemas
- **MINOR**: New features that are backwards-compatible
- **PATCH**: Bug fixes and security patches

## Configuration Schema Versioning

### Current Schema Version

The current configuration schema version is **v0.2**. This is defined in:

```python
# src/quivra/config/versioning.py
CURRENT_CONFIG_VERSION = SchemaVersion(0, 2)
```

### Version Field

Configuration files can include an explicit `version` field:

```yaml
version: "0.2"

sources:
  - name: my_data
    files:
      - alias: main
        path: data.csv

validate:
  - name: check_data
    dataset: my_data
    scope: table
    checks:
      - row_count
```

If `version` is omitted, Quivra infers it: a config carrying a current
top-level key (`sources`, `datasets`, `data_sources`, `validate`,
`analysis_tasks`) is treated as current, and anything else is treated as
legacy v0.1 and auto-migrated.

### Migration System

Quivra includes an automatic migration system that upgrades older configuration formats:

```python
# src/quivra/config/versioning.py

class MigrationV0_1ToV0_2(Migration):
    source_version = SchemaVersion(0, 1)
    target_version = SchemaVersion(0, 2)
```

**Migration workflow:**
1. `ConfigMigrator.detect_version()` identifies the config version
2. If older than `CURRENT_CONFIG_VERSION`, migrations are applied in sequence
3. Each migration transforms the config dict to the next version
4. Warnings are logged for version downgrades (newer config with older library)

### Adding New Migrations

To add a migration from v0.2 to v0.3:

```python
@register_migration
class MigrationV0_2ToV0_3(Migration):
    source_version = SchemaVersion(0, 2)
    target_version = SchemaVersion(0, 3)
    description = "Add new_feature support"

    def apply(self, data: dict[str, Any]) -> dict[str, Any]:
        # Transform config structure
        data["version"] = "0.3"
        # ... apply transformations
        return data
```

## Python API Versioning

### Public API Surface

The public API is defined by `src/quivra/__init__.py`:

```python
__all__ = [
    "RootConfig",
    "load_config",
    "run_pipeline",
    "ExitCode",
    # ... other public exports
]
```

**Stability guarantees:**
- Symbols in `__all__` are considered public and follow semver
- Internal modules (names starting with `_`) may change without notice
- Submodules not re-exported in `__init__.py` are considered internal

### Deprecation Policy

1. **Deprecation warning**: Feature marked deprecated with `warnings.warn(DeprecationWarning)`
2. **Documentation**: Deprecation noted in CHANGELOG and docstrings
3. **Removal**: After at least one minor release, deprecated features may be removed in the next major version

Example:
```python
import warnings

def old_function():
    warnings.warn(
        "old_function is deprecated and will be removed in v1.0. "
        "Use new_function instead.",
        DeprecationWarning,
        stacklevel=2
    )
    return new_function()
```

### Version Introspection

```python
import quivra

print(quivra.__version__)  # e.g., "0.3.0"
```

## CLI Versioning

### Command Stability

CLI commands and flags follow these stability levels:

| Level | Prefix | Meaning |
|-------|--------|---------|
| Stable | (none) | Will not change incompatibly |
| Experimental | `--experimental-` | May change or be removed |
| Internal | `--debug-` | For debugging only, no stability |

### Version Display

```bash
quivra --version
# quivra 0.3.0
```

### Exit Codes

Exit codes are part of the stable API:

| Code | Meaning |
|------|---------|
| 0 | Success |
| 1 | General error |
| 2 | Configuration error |
| 3 | Threshold violation |

## Metrics Versioning

Metric behavior is versioned implicitly through the package version:

- Metric parameters are validated by Pydantic models
- New parameters are added with defaults (backwards-compatible)
- Behavior changes that affect results are documented in CHANGELOG

### Metric Identifier Format

Metrics are identified by name. To support future versioned metrics:

```yaml
# Current (unversioned, uses latest)
metrics:
  - row_count

# Future (explicit version)
metrics:
  - name: row_count
    version: "1.0"
```

## Output Schema Versioning

Output formats (JSON, Parquet) include schema information:

```json
{
  "quivra_version": "0.3.0",
  "schema_version": "1.0",
  "results": [...]
}
```

## Best Practices

### For Users

1. **Pin versions** in `requirements.txt` or `pyproject.toml`:
   ```toml
   quivra = ">=0.3,<1.0"
   ```

2. **Include version in configs** for reproducibility:
   ```yaml
   version: "0.2"
   ```

3. **Test upgrades** in staging before production

### For Contributors

1. **Add migrations** when changing config schema
2. **Update CHANGELOG** for all user-facing changes
3. **Add deprecation warnings** before removing features
4. **Update `__all__`** when adding public APIs

## Version History

| Config Version | Package Version | Changes |
|----------------|-----------------|---------|
| v0.1 | 0.1.x | Initial legacy format |
| v0.2 | 0.2.x+ | Normalized sources/analysis_tasks structure |

---

## See Also

- [CONFIG_REFERENCE.md](CONFIG_REFERENCE.md) - Configuration syntax
- [CHANGELOG.md](../CHANGELOG.md) - Release history
- [PLUGINS.md](PLUGINS.md) - Plugin development
