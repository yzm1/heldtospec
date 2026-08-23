# Plugin API Versioning

## Overview

Quivra's plugin system uses Python entry points to discover and load external plugins. As of Quivra 0.3.0, we've established a **Plugin API v1** that defines stable interfaces for:

- **Metrics** (`quivra.metrics` entry points)
- **Output Targets** (`quivra.outputs` entry points) 
- **Data Sources** (`quivra.ingest` entry points)

This document describes our versioning strategy and compatibility guarantees.

---

## API Versions

### v1 (Quivra 0.3.x)

**Status:** Stable  
**Supported Quivra Versions:** 0.3.0+  
**Breaking Changes Expected:** No (semver minor/patch only)

**Interfaces:**
- Metrics: Functions decorated with `@register` returning `MetricResult`
- Outputs: Classes inheriting `OutputTarget` with `write(result, config)` method
- Data Sources: Classes implementing `DataSourcePlugin` protocol with `can_handle()` and `load()` methods

**Plugin Requirements:**
```toml
# pyproject.toml
[project]
dependencies = [
    "quivra>=0.3.0,<0.4.0",  # Pin to v1 API (0.3.x series)
]

[project.entry-points."quivra.metrics"]
my_metrics = "my_package.metrics"

[project.entry-points."quivra.outputs"]
my_output = "my_package.outputs:MyOutput"

[project.entry-points."quivra.ingest"]
my_source = "my_package.sources:MySourcePlugin"
```

---

## Versioning Strategy

Quivra follows **Semantic Versioning** for the plugin API:

- **MAJOR (0.x → 1.x):** Breaking changes to plugin interfaces
- **MINOR (0.3 → 0.4):** New features, backward-compatible API additions
- **PATCH (0.3.0 → 0.3.1):** Bug fixes, no API changes

### Compatibility Guarantees

| Quivra Version | Plugin API Version | Compatibility |
|----------------|-------------------|---------------|
| 0.3.x | v1 | Fully supported |
| 0.4.x | v2 (future) | May require plugin updates |
| 1.0.x | v3 (future) | Stable public API, long-term support |

**Plugin developers should:**
1. Pin to a single minor version range: `quivra>=0.3.0,<0.4.0`
2. Test against the minimum supported version (0.3.0)
3. Monitor release notes for deprecation warnings

---

## Plugin Development Guidelines

### 1. Declare API Version Compatibility

Always pin your plugin to a specific Quivra minor version series:

```toml
[project]
dependencies = [
    "quivra>=0.3.0,<0.4.0",  # ✅ Good: Pins to v1 API
]
```

**Avoid:**
```toml
dependencies = [
    "quivra>=0.3.0",  # ❌ Bad: May break on 0.4.0
    "quivra",          # ❌ Bad: No version constraint
]
```

### 2. Use Stable Interfaces

Import from stable modules:

```python
# ✅ Stable v1 imports
from quivra import register
from quivra.output import OutputTarget
from quivra.ingest import DataSourcePlugin
from quivra.results import MetricResult

# ❌ Avoid internal/unstable imports
from quivra.internal.core import _private_function  # May break
```

### 3. Handle Version Checks (Optional)

For robust plugins, check Quivra version at runtime:

```python
import importlib.metadata

def check_quivra_version():
    version = importlib.metadata.version("quivra")
    major, minor, _ = version.split(".")
    
    if (int(major), int(minor)) != (0, 3):
        raise RuntimeError(
            f"Plugin requires Quivra 0.3.x, found {version}"
        )

check_quivra_version()
```

---

## Deprecation Policy

When we need to make breaking changes:

1. **Deprecation Warning** (at least one minor version before removal)
   - Old API continues to work
   - Warnings logged when deprecated features are used
   - Migration guide published

2. **Breaking Change** (next major/minor version)
   - Old API removed or changed
   - Plugin API version incremented
   - Clear upgrade path documented

### Example Timeline

| Version | Change |
|---------|--------|
| 0.3.0 | Introduce Plugin API v1 |
| 0.3.5 | Deprecate `old_function()`, add `new_function()` |
| 0.4.0 | Remove `old_function()`, Plugin API v2 released |

---

## Migration Between API Versions

### Future: v1 → v2 Migration

When Plugin API v2 is released (hypothetical):

1. **Update pyproject.toml:**
   ```toml
   dependencies = [
       "quivra>=0.4.0,<0.5.0",  # Upgrade to v2 API
   ]
   ```

2. **Follow migration guide** (to be published in release notes)

3. **Test thoroughly** against new Quivra version

4. **Update plugin version** to signal API v2 compatibility

---

## Plugin Discovery Process

Quivra discovers plugins at runtime using Python's `importlib.metadata.entry_points`:

```python
from importlib.metadata import entry_points

# Load metric plugins
eps = entry_points(group="quivra.metrics")
for ep in eps:
    module = ep.load()  # Import plugin module
    # Discover @register decorated functions
```

**Plugin Loading:**
1. Quivra scans for entry points in installed packages
2. Imports plugin modules
3. Discovers decorated classes/functions via registries
4. Validates plugin compatibility (future: version checks)

---

## Best Practices

### For Plugin Authors

- ✅ Pin Quivra to a specific minor version series
- ✅ Test against minimum supported Quivra version
- ✅ Document which Quivra versions your plugin supports
- ✅ Use type hints and follow Quivra coding style
- ✅ Handle errors gracefully (don't crash Quivra)
- ✅ Log informative messages using `quivra.log.logger`

### For Plugin Users

- ✅ Check plugin compatibility before installing
- ✅ Update plugins when upgrading Quivra minor versions
- ✅ Report compatibility issues to plugin maintainers

---

## Reference Documentation

- **Plugin Development:** [docs/plugins.md](plugins.md)
- **Plugin Template:** [examples/plugin-template/](../examples/plugin-template/)
- **API Stability:** [docs/DEVELOPMENT.md](DEVELOPMENT.md)

---

## Version History

| Date | API Version | Quivra Version | Changes |
|------|-------------|----------------|---------|
| 2026-01-10 | v1 | 0.3.0 | Initial plugin API versioning documented |

---

## Questions?

- **GitHub Issues:** Report compatibility problems
- **Discussions:** Ask questions about plugin development
- **Examples:** See `examples/plugin-template/` for working template
