# Plugin Compatibility

Quivra plugins are ordinary Python packages discovered through entry points.
Compatibility is expressed with the plugin distribution's installed
`Requires-Dist` metadata; there is no separate version value in an entry-point
declaration. Before importing an external entry point, Quivra parses exactly
one active, versioned `quivra` requirement and verifies that it contains the
running Quivra version. Missing, unversioned, malformed, or incompatible
requirements raise `PluginCompatibilityError` instead of silently omitting the
plugin.

## Current compatibility range

The repository's plugin template targets the Quivra 0.3 minor series:

```toml
[project]
dependencies = [
    "quivra>=0.3.0,<0.4.0",
]
```

That range is deliberately narrow for a 0.x package. Expand it only after the
plugin's tests pass against the additional Quivra release series.

## Contracts used by plugins

| Extension | Entry-point group | Current contract |
|---|---|---|
| Metrics | `quivra.metrics` | Importable module whose `@register` calls run on import |
| File loaders | `quivra.loaders` | Callable returning `polars.LazyFrame` |
| Sources | `quivra.ingest` | Class satisfying `DataSourcePlugin` |
| Outputs | `quivra.outputs` | Class satisfying `OutputTarget` |
| Scopes | `quivra.scopes` | Subclass of `Scope` |
| Hooks | `quivra.hooks` | Subclass of `PipelineHook` |

The concrete signatures and examples are documented in the
[Plugin System](plugins.md). `quivra.stable` versions the application-facing
Python API, but plugin interfaces live in their owning modules and should be
pinned and tested separately.

## Release policy for plugin authors

For each Quivra minor series:

1. Test the plugin against the lowest and highest Quivra versions allowed by
   its dependency range.
2. Keep the upper bound at the next untested minor release.
3. Read the Quivra changelog before widening the bound.
4. Publish a plugin release when widening compatibility or adapting an
   interface.

For example, after successfully testing a later series, a plugin may widen its
range in a new release:

```toml
dependencies = [
    "quivra>=0.3.0,<0.5.0",
]
```

Do not widen the range based only on import success; exercise discovery and the
plugin's runtime behavior.

## Compatibility test matrix

A package can derive a small CI matrix from the dependency range. Until a
Quivra release is available from a package index, install the corresponding
source checkout or a wheel built from it before installing the plugin. For
example, a workflow that has prepared versioned wheels as artifacts can run:

```yaml
strategy:
  matrix:
    quivra-wheel: ["quivra-0.3.0-py3-none-any.whl", "quivra-0.4.0-py3-none-any.whl"]

steps:
  - uses: actions/download-artifact@v4
    with:
      name: ${{ matrix.quivra-wheel }}
  - run: pip install "${{ matrix.quivra-wheel }}" .
  - run: pytest
  - run: quivra plugins entrypoints
```

Also run an end-to-end config for each entry-point type the package exposes:

- a metric appears in `quivra plugins list --metrics` and executes;
- a loader appears in `--loaders` and reads its extension;
- an output appears in `--outputs` and receives a real result;
- a scope loads by its configured name and yields valid slices;
- a hook receives the expected lifecycle events.

## Runtime version checks

Quivra performs the ordinary dependency-metadata check centrally for all six
entry-point groups; plugins should not duplicate it. When a plugin has an
additional feature-specific reason to reject a version at runtime, use
`packaging` specifiers:

```python
from importlib.metadata import version

from packaging.specifiers import SpecifierSet
from packaging.version import Version

SUPPORTED = SpecifierSet(">=0.3.0,<0.4.0")

if Version(version("quivra")) not in SUPPORTED:
    raise RuntimeError("This plugin requires Quivra >=0.3.0,<0.4.0")
```

This handles pre-releases and multi-digit version components correctly.

## Discovery and duplicate policy

Every group is ordered by `(group, name, value)` before loading. Two installed
entry points with the same name in one group, or a plugin that replaces an
already registered loader, output, scope, or metric name, fails with
`PluginRegistrationError` by default. Import and contract failures raise
`PluginLoadError`; they are never reduced to warnings followed by a partial
registry.

Replacement must be selected explicitly with
`quivra.plugin_contract.DuplicatePolicy.REPLACE` on the low-level discovery
API before that registry's first lookup. In-process loader, output, source, and
scope decorators use the corresponding `override=True` keyword. Applications
should prefer unique, namespaced registrations; replacement is intended for a
controlled migration, not normal plugin composition.

## See also

- [Plugin System](plugins.md)
- [Plugin Template](https://github.com/yzm1/quivra/tree/main/examples/plugin-template)
- [API Versioning](API_VERSIONING.md)
