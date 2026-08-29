# Plugin System

Lydite discovers extensions through Python package entry points. An installed
package can add file loaders, source handlers, outputs, metric bundles, scopes,
or pipeline hooks without modifying Lydite itself.

All six groups use the same fail-closed discovery contract. Lydite sorts entry
points deterministically, verifies the installed distribution's versioned
`lydite` dependency before importing it, rejects duplicate names by default,
and raises a typed `PluginCompatibilityError`, `PluginRegistrationError`, or
`PluginLoadError` for invalid plugins. A broken installed plugin is not
silently skipped. See [Plugin Compatibility](PLUGIN_API_VERSIONING.md).

## Extension points

| Entry-point group | Loaded object | Purpose |
|---|---|---|
| `lydite.loaders` | loader function | Read another file extension |
| `lydite.ingest` | `DataSourcePlugin` class | Handle a `FileSource` or `DatabaseSource` |
| `lydite.outputs` | `OutputTarget` class | Deliver completed validation results |
| `lydite.metrics` | importable module | Register metrics on import |
| `lydite.scopes` | `Scope` class | Define a slicing strategy |
| `lydite.hooks` | `PipelineHook` class | Observe pipeline lifecycle events |

Inspect the active environment with:

```bash
lydite plugins list
lydite plugins list --verbose
lydite plugins list --metrics
lydite plugins list --loaders
lydite plugins list --outputs
lydite plugins entrypoints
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
[project.entry-points."lydite.loaders"]
".xyz" = "my_package.loaders:read_xyz"
```

A path-only loader is also accepted; Lydite retries without the `columns`
keyword when the loader does not support projection.

## Data-source handlers

A source handler implements the runtime-checkable `DataSourcePlugin` protocol.
It is instantiated when entry points are discovered:

```python
import polars as pl

from lydite.config import FileSource
from lydite.ingest.base import DataSourceDefinition, DataSourcePlugin


class ApiSchemeSource(DataSourcePlugin):
    def can_handle(self, source: DataSourceDefinition) -> bool:
        return isinstance(source, FileSource) and source.path.startswith("api://")

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        # Resolve source.path and return the records.
        return pl.LazyFrame({"value": []})
```

```toml
[project.entry-points."lydite.ingest"]
api_source = "my_package.sources:ApiSchemeSource"
```

`can_handle()` should be fast and side-effect free. Source plugins operate on
the existing `FileSource | DatabaseSource` configuration union; custom keys are
not accepted by those strict config models.

## Output targets

An output class supplies `write(result, config)`. Its entry-point name is the
`type` used in the YAML `outputs` list:

```python
from typing import Any

from lydite import ValidationResult
from lydite.output import OutputTarget


class ArchiveOutput(OutputTarget):
    def write(self, result: ValidationResult, config: dict[str, Any]) -> None:
        result.results.write_parquet(config["path"])
```

```toml
[project.entry-points."lydite.outputs"]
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
from lydite import register


@register(description="Count rows", input_mode="slice")
def custom_row_count(df: pl.LazyFrame) -> int:
    return df.select(pl.len()).collect().item()
```

```toml
[project.entry-points."lydite.metrics"]
my_metrics = "my_package.metrics"
```

See [Custom Metrics](CUSTOM_METRICS.md) for parameters, capabilities, testing,
and `MetricResult`.

## Scopes

A scope entry point resolves to a subclass of `Scope`. The entry-point name is
the configured scope name:

```toml
[project.entry-points."lydite.scopes"]
geo_region = "my_package.scopes:GeoRegionScope"
```

The class defines an options model, validates options against the input schema,
and yields `(slice_data, context_metadata)` pairs from `generate_slices()`.
See [Custom Scopes](CUSTOM_SCOPES.md) for a complete implementation.

## Hooks

Hook classes inherit `PipelineHook` and override only the lifecycle methods
they need:

```python
from lydite.hooks.base import PipelineHook


class AuditHook(PipelineHook):
    def on_task_error(self, task, error):
        print(f"{task.name}: {error}")

    def on_pipeline_end(self, result):
        # The same lydite.ValidationResult returned to the caller.
        print(result.status, result.metadata["run_id"])
```

```toml
[project.entry-points."lydite.hooks"]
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
lydite-my-plugin/
├── pyproject.toml
└── src/
    └── lydite_my_plugin/
        ├── __init__.py
        ├── metrics.py
        └── outputs.py
```

Generate the repository's working template with:

```bash
lydite create-plugin lydite-my-plugin
```

The generated project includes metric, loader, output, and test examples. Pin
its Lydite dependency to the version series you test; see
[Plugin Compatibility](PLUGIN_API_VERSIONING.md).

## Testing

Test the callable directly, then test discovery from an installed wheel. The
repository template demonstrates both metric execution and output payloads.
Useful checks after installation are:

```bash
lydite plugins entrypoints
lydite plugins list --verbose
lydite --validate-config -c example.yaml
```

## Bundled integrations

Core includes the registered file loaders listed in the
[configuration reference](CONFIG_REFERENCE.md#supported-file-formats) and the
built-in outputs listed in [Output Plugins](CUSTOM_OUTPUTS.md#built-in-outputs).
Optional metric distributions in this repository are `lydite-ml`,
`lydite-stats`, and `lydite-llm`.
