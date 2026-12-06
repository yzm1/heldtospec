# Plugin system

HeldToSpec discovers extensions through Python package entry points. An installed
package can add file loaders, source handlers, outputs, metric bundles, scopes,
or pipeline hooks without modifying HeldToSpec itself.

All six groups use the same fail-closed discovery contract. HeldToSpec sorts entry
points deterministically, verifies the installed distribution's versioned
`heldtospec` dependency before importing it, rejects duplicate names by default,
and raises a typed `PluginCompatibilityError`, `PluginRegistrationError`, or
`PluginLoadError` for invalid plugins. A broken installed plugin is not
silently skipped. See [Plugin Compatibility](PLUGIN_API_VERSIONING.md).

## Extension points

| Entry-point group | Loaded object | Purpose |
|---|---|---|
| `heldtospec.loaders` | loader function | Read another file extension |
| `heldtospec.ingest` | `DataSourcePlugin` class | Handle a `FileSource` or `DatabaseSource` |
| `heldtospec.outputs` | `OutputTarget` class | Deliver completed validation results |
| `heldtospec.metrics` | importable module | Register metrics on import |
| `heldtospec.scopes` | `Scope` class | Define a slicing strategy |
| `heldtospec.hooks` | `PipelineHook` class | Observe pipeline lifecycle events |

Inspect the active environment with:

```bash
heldtospec plugins list
heldtospec plugins list --verbose
heldtospec plugins list --metrics
heldtospec plugins list --loaders
heldtospec plugins list --outputs
heldtospec plugins entrypoints
```

## File loaders

The entry-point name is the file extension. A loader receives the path and may
accept a projected column tuple:

```python
import polars as pl


def read_xyz(
    path: str,
    columns: tuple[str, ...] | None = None,
) -> pl.LazyFrame:
    frame = pl.scan_csv(path)
    return frame.select(list(columns)) if columns else frame
```

```toml
[project.entry-points."heldtospec.loaders"]
".xyz" = "my_package.loaders:read_xyz"
```

A path-only loader also works. HeldToSpec inspects the loader's signature and,
when it does not accept a `columns` keyword, calls it with the path alone.

## Data-source handlers

A source handler implements the runtime-checkable `DataSourcePlugin` protocol.
It is instantiated when entry points are discovered:

```python
import polars as pl

from heldtospec.config import FileSource
from heldtospec.ingest.base import DataSourceDefinition, DataSourcePlugin


class ApiSchemeSource(DataSourcePlugin):
    def can_handle(self, source: DataSourceDefinition) -> bool:
        return isinstance(source, FileSource) and source.path.startswith("api://")

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        # Resolve source.path and return the records.
        return pl.LazyFrame({"value": []})
```

```toml
[project.entry-points."heldtospec.ingest"]
api_source = "my_package.sources:ApiSchemeSource"
```

`can_handle()` should be fast and side-effect free. Source plugins operate on
the existing `FileSource | DatabaseSource` configuration union; those strict
config models reject custom keys.

## Output targets

An output class supplies `write(result, config)`. Its entry-point name is the
`type` used in the YAML `outputs` list:

```python
from typing import Any

from heldtospec import ValidationResult
from heldtospec.output import OutputTarget


class ArchiveOutput(OutputTarget):
    def write(self, result: ValidationResult, config: dict[str, Any]) -> None:
        result.results.write_parquet(config["path"])
```

```toml
[project.entry-points."heldtospec.outputs"]
archive = "my_package.outputs:ArchiveOutput"
```

```yaml
outputs:
  - type: archive
    path: results/quality.parquet
```

See [Output Plugins](CUSTOM_OUTPUTS.md) for the result contract and bundled
output types.

## Metric bundles

A metric entry point resolves to a module. Importing that module must execute
the `@register` decorators:

```python
# my_package/metrics.py
import polars as pl
from heldtospec import register


@register(description="Count rows", input_mode="slice")
def custom_row_count(df: pl.LazyFrame) -> int:
    return df.select(pl.len()).collect().item()
```

```toml
[project.entry-points."heldtospec.metrics"]
my_metrics = "my_package.metrics"
```

See [Custom Metrics](CUSTOM_METRICS.md) for parameters, capabilities, testing,
and `MetricResult`.

## Scopes

A scope entry point resolves to a subclass of `Scope`. The entry-point name is
the configured scope name:

```toml
[project.entry-points."heldtospec.scopes"]
geo_region = "my_package.scopes:GeoRegionScope"
```

The class defines an options model, validates options against the input schema,
and yields `(slice_data, context_metadata)` pairs from `generate_slices()`.
See [Custom Scopes](CUSTOM_SCOPES.md) for a complete implementation.

## Hooks

Hook classes inherit `PipelineHook` and override only the lifecycle methods
they need:

```python
from heldtospec.hooks.base import PipelineHook


class AuditHook(PipelineHook):
    def on_task_error(self, task, error):
        print(f"{task.name}: {error}")

    def on_pipeline_end(self, result):
        # The same heldtospec.ValidationResult returned to the caller.
        print(result.status, result.metadata["run_id"])
```

```toml
[project.entry-points."heldtospec.hooks"]
audit = "my_package.hooks:AuditHook"
```

Available callbacks are `on_pipeline_start`, `on_data_source_loaded`,
`on_task_start`, `on_task_success`, `on_task_error`, and `on_pipeline_end`.
The terminal callback receives the canonical `ValidationResult`. Hook
outcomes are appended to `result.action_outcomes`. Ordinary hook exceptions are
logged and do not stop other hooks from receiving the terminal event; process
interrupts are re-raised only after every hook has received it.

## Package layout

```text
heldtospec-my-plugin/
├── README.md
├── pyproject.toml
├── src/
│   └── heldtospec_my_plugin/
│       ├── __init__.py
│       ├── loaders.py
│       ├── metrics.py
│       └── outputs.py
└── tests/
    ├── __init__.py
    └── test_metrics.py
```

Generate the repository's working template with:

```bash
heldtospec create-plugin heldtospec-my-plugin
```

The generated project includes metric, loader, output, and test examples. Pin
its HeldToSpec dependency to the version series you test; see
[Plugin Compatibility](PLUGIN_API_VERSIONING.md).

## Testing

Test the callable directly, then test discovery from an installed wheel. The
repository template demonstrates both metric execution and output payloads.
Useful checks after installation are:

```bash
heldtospec plugins entrypoints
heldtospec plugins list --verbose
heldtospec --validate-config -c example.yaml
```

## Bundled integrations

Core includes the registered file loaders listed in the
[configuration reference](CONFIG_REFERENCE.md#supported-file-formats) and the
built-in outputs listed in [Output Plugins](CUSTOM_OUTPUTS.md#built-in-outputs).
Optional metric distributions in this repository are `heldtospec-ml`,
`heldtospec-stats`, and `heldtospec-llm`. They are not published to PyPI;
install them from a clone of the repository, for example
`python -m pip install ./packages/heldtospec-ml`.
