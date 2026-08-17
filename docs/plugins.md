# Quivra Plugin System

Quivra features a comprehensive plugin system allowing you to extend its capabilities without modifying the core codebase. The system is built on Python's native `entry_points` mechanism, enabling standard Python packages to register new functionality.

> **📖 See Also:**  
> [PLUGIN_API_VERSIONING.md](PLUGIN_API_VERSIONING.md) - API versioning strategy and compatibility guarantees

## Extension Points

Quivra presently supports five types of plugins:

| Plugin Type | Entry Point Group | Use Case |
|-------------|-------------------|----------|
| **Data Loaders** | `quivra.loaders` | Support new file extensions (e.g., `.xyz`, `.custom`) |
| **Data Sources** | `quivra.ingest` | Support complex data origins (e.g., Databases, APIs) |
| **Output Targets** | `quivra.outputs` | Custom reporting & telemetry (e.g., Slack, Datadog) |
| **Metrics** | `quivra.metrics` | Domain-specific analysis logic |
| **Scopes** | `quivra.scopes` | Custom data slicing strategies (e.g., temporal windows) |
| **Hooks** | `quivra.hooks` | Event-driven middleware (e.g., Audit Logging, Notifications) |

**Plugin API Version:** v1 (Quivra 0.3.x)  
**Compatibility:** Pin plugins to `quivra>=0.3.0,<0.4.0` for API stability

---

## Entry Point Groups Reference

This section provides a complete reference for all supported entry point groups.

### `quivra.loaders` - File Format Loaders

**Purpose**: Register functions that can load files with specific extensions into Polars LazyFrames.

**Entry Point Name**: The file extension including the dot (e.g., `.xyz`, `.custom`)

**Expected Signature**:
```python
def loader_function(path: str) -> pl.LazyFrame:
    ...
```

**pyproject.toml Example**:
```toml
[project.entry-points."quivra.loaders"]
".xyz" = "my_package.loaders:read_xyz"
".custom" = "my_package.loaders:read_custom"
```

**Discovery**: Loaders are discovered at import time via `importlib.metadata.entry_points()`.

---

### `quivra.ingest` - Data Source Plugins

**Purpose**: Register classes that can load data from non-file sources (APIs, databases, streams).

**Entry Point Name**: A unique identifier for your source type

**Expected Interface**: Must implement `DataSourcePlugin` protocol:
```python
from quivra.ingest.base import DataSourcePlugin, DataSourceDefinition
import polars as pl

class MySource(DataSourcePlugin):
    def can_handle(self, source: DataSourceDefinition) -> bool:
        """Return True if this plugin should handle the source."""
        ...

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        """Load and return the data as a LazyFrame."""
        ...
```

**pyproject.toml Example**:
```toml
[project.entry-points."quivra.ingest"]
"kafka_source" = "my_package.sources:KafkaSource"
"rest_api" = "my_package.sources:RestApiSource"
```

**Discovery**: Plugins are instantiated and checked via `can_handle()` during source loading.

---

### `quivra.outputs` - Output Target Plugins

**Purpose**: Register classes that handle pipeline results (notifications, metrics export, etc.).

**Entry Point Name**: The `type` value used in YAML config (e.g., `slack`, `datadog`)

**Expected Interface**: Must implement `OutputTarget` protocol:
```python
from typing import Any
from quivra.output.base import OutputTarget

class MyOutput(OutputTarget):
    def write(self, result: Any, config: dict[str, Any]) -> None:
        """Write results to the target destination."""
        ...
```

**pyproject.toml Example**:
```toml
[project.entry-points."quivra.outputs"]
"slack" = "my_package.outputs:SlackNotifier"
"webhook" = "my_package.outputs:WebhookOutput"
```

**YAML Usage**:
```yaml
outputs:
  - type: slack
    webhook_url: "https://..."
```

**Discovery**: Outputs are matched by `type` field in the outputs config section.

---

### `quivra.metrics` - Metric Bundles

**Purpose**: Register modules containing metric functions decorated with `@register`.

**Entry Point Name**: A unique identifier for your metric bundle

**Expected Structure**: A module where metrics are defined using the `@register` decorator:
```python
from quivra.registry import register

@register
def my_custom_metric(df: pl.LazyFrame, param: str) -> float:
    """A custom metric implementation."""
    ...
```

**pyproject.toml Example**:
```toml
[project.entry-points."quivra.metrics"]
"finance_metrics" = "my_company.metrics.finance"
"compliance_checks" = "my_company.metrics.compliance"
```

**Discovery**: Modules are imported during Quivra startup, triggering `@register` decorators.

---

### `quivra.scopes` - Scope Strategies

**Purpose**: Register classes that define new ways to slice data for analysis.

**Entry Point Name**: The `scope` name used in YAML config (e.g., `temporal_window`)

**Expected Interface**: Must inherit from `quivra.scopes.strategies.base.Scope`:
```python
from quivra.scopes.strategies.base import Scope

class TemporalScope(Scope):
    def generate_slices(self, dataframe, task_config, validated_options):
        # ... logic to yield slices ...
        yield (label, slice_df)
```

**pyproject.toml Example**:
```toml
[project.entry-points."quivra.scopes"]
"temporal_window" = "my_package.scopes:TemporalScope"
```

**Discovery**: Available as `scope: temporal_window` in `analysis_tasks`.

---

### `quivra.hooks` - Event Middleware

**Purpose**: Register classes that react to pipeline lifecycle events (e.g., pipeline start, task error).

**Entry Point Name**: A unique identifier for the hook (e.g., `audit_logger`).

**Expected Interface**: Must inherit from `quivra.hooks.base.PipelineHook`.

```python
from quivra.hooks.base import PipelineHook

class AuditHook(PipelineHook):
    def on_task_error(self, task, error):
        print(f"ALERT: Task {task.name} failed with {error}")
```

**pyproject.toml Example**:
```toml
[project.entry-points."quivra.hooks"]
"audit_logger" = "my_package.hooks:AuditHook"
```

**Discovery**: Loaded automatically by `HookManager` at pipeline startup.

---

### Discovering Installed Plugins

Use Python's `importlib.metadata` to list installed plugins:

```python
from importlib.metadata import entry_points

# List all Quivra entry point groups
for group in ["quivra.loaders", "quivra.ingest", "quivra.outputs", "quivra.metrics", "quivra.scopes", "quivra.hooks"]:
    eps = entry_points(group=group)
    print(f"\n{group}:")
    for ep in eps:
        print(f"  {ep.name} -> {ep.value}")
```

Or use the CLI (if available):
```bash
quivra plugins list  # Shows all registered plugins
```

---

## 1. Data Loaders

Use Data Loaders when you have a file-based workflow but need to support a custom file format that Quivra doesn't understand by default.

### Interface

A loader is a simple function that accepts a file path `str` and returns a `polars.LazyFrame`.

```python
import polars as pl

def read_custom_format(path: str) -> pl.LazyFrame:
    # Logic to parse file...
    return pl.LazyFrame({...})
```

### Registration

In your `pyproject.toml`:

```toml
[project.entry-points."quivra.loaders"]
".custom" = "my_plugin.loaders:read_custom_format"
```

The entry point name (e.g., `.custom`) is the file extension this loader will handle.

---

## 2. Data Sources

Use Data Source plugins when you need to load data from something that isn't a file on disk—like a SQL database, a REST API, or a cloud stream.

### Interface

Plugins must implement the `DataSourcePlugin` protocol (`quivra.ingest.base.DataSourcePlugin`).

```python
from quivra.ingest.base import DataSourcePlugin, DataSourceDefinition
import polars as pl

class MyApiSource(DataSourcePlugin):
    def can_handle(self, source: DataSourceDefinition) -> bool:
        # Check if source config matches this plugin's schema
        # e.g., source object has a 'type' attribute intended for this plugin
        return getattr(source, "type", "") == "my_api"

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        # Connect to API and return LazyFrame
        return pl.LazyFrame({...})
```

### Registration

In your `pyproject.toml`:

```toml
[project.entry-points."quivra.ingest"]
"my_api_source" = "my_plugin.sources:MyApiSource"
```

---

## 3. Output Targets (Telemetry)

Output plugins handle the results of a Quivra run. This is the integration point for **Telemetry**, **CI/CD**, and **Reporting**. You can use this to send validation results to Slack, Datadog, S3, or custom dashboards.

### Interface

Plugins must implement the `OutputTarget` protocol (`quivra.output.base.OutputTarget`).

```python
from typing import Any
from quivra.output.base import OutputTarget

class SlackNotifier(OutputTarget):
    def write(self, result: Any, config: dict[str, Any]) -> None:
        """
        Args:
            result: The ValidationResult object containing metrics & status.
            config: The dict section from 'outputs' in the YAML config.
        """
        if result.failed_checks > 0:
            # Send alert to Slack
            webhook_url = config.get("webhook_url")
            # ... send POST request ...
```

### Registration

In your `pyproject.toml`:

```toml
[project.entry-points."quivra.outputs"]
"slack" = "my_plugin.outputs:SlackNotifier"
```

### Usage

Once installed, users can reference your plugin in their `quivra.yaml`:

```yaml
outputs:
  - type: slack
    webhook_url: "https://hooks.slack.com/..."
```

---

## 4. Custom Metrics

Metrics are the core logic of Quivra. You can bundle domain-specific metrics into a plugin package to share across teams.

### Interface

Metrics use the `@register` decorator. See [CUSTOM_METRICS.md](CUSTOM_METRICS.md) for implementation details.

### Registration

In your `pyproject.toml`:

```toml
[project.entry-points."quivra.metrics"]
"marketing_bundle" = "my_company.metrics_bundle"
```

*Note: The entry point value should point to a module where your metrics are defined/imported, so the decorator runs on import.*

---

## Developing a Plugin

### Project Structure (Example)

```
quivra-plugins-marketing/
├── pyproject.toml
└── src/
    └── marketing_plugins/
        ├── __init__.py
        ├── metrics.py
        └── loaders.py
```

### Testing

You can verify your plugin is detected using the Python interactive shell:

```python
from importlib.metadata import entry_points
print(entry_points(group="quivra.loaders"))
```

## See Also

- [CUSTOM_METRICS.md](CUSTOM_METRICS.md) - Deep dive on Metric implementation
- [LIBRARY_USAGE.md](LIBRARY_USAGE.md) - Using Quivra as a library

---

## Community Plugins

This section lists community-contributed plugins for Quivra. To add your plugin, submit a PR to the documentation.

### Official Plugins

These plugins are maintained by the Quivra team:

| Plugin | Type | Description |
|--------|------|-------------|
| (Core) | All | Built-in loaders, metrics, and outputs |

### Output Integrations

| Plugin | Type | Description | Install |
|--------|------|-------------|---------|
| **Slack** (built-in) | output | Slack webhook notifications | Built into core |
| *Coming soon* | output | Datadog metrics | `pip install quivra-datadog` |
| *Coming soon* | output | PagerDuty alerts | `pip install quivra-pagerduty` |

### Data Loaders

| Plugin | Extension(s) | Description | Install |
|--------|--------------|-------------|---------|
| *Coming soon* | `.avro` | Apache Avro files | `pip install quivra-avro` |
| *Coming soon* | `.orc` | ORC files | `pip install quivra-orc` |

### Metric Bundles

| Plugin | Domain | Description | Install |
|--------|--------|-------------|---------|
| *Coming soon* | Finance | Financial data validation | `pip install quivra-finance` |
| *Coming soon* | Healthcare | HIPAA/HL7 compliance checks | `pip install quivra-healthcare` |

### Submitting Your Plugin

To list your plugin here:

1. **Publish to PyPI**: Your plugin must be installable via `pip install`
2. **Follow conventions**: Use `quivra-*` naming pattern
3. **Document usage**: Include README with examples
4. **Submit PR**: Add entry to this table in PLUGINS.md

### Plugin Development Tips

1. **Namespace**: Use unique names to avoid conflicts
2. **Dependencies**: Keep optional dependencies minimal
3. **Testing**: Test against multiple Quivra versions
4. **Versioning**: Follow semver for compatibility

```bash
# Create a new plugin package
mkdir quivra-my-plugin
cd quivra-my-plugin

# Initialize with uv or pip
uv init
# or
python -m venv .venv && source .venv/bin/activate
```

Example `pyproject.toml`:

```toml
[project]
name = "quivra-my-plugin"
version = "0.1.0"
dependencies = ["quivra>=0.3"]

[project.entry-points."quivra.metrics"]
my_plugin = "my_plugin.metrics"

[project.entry-points."quivra.outputs"]
my_output = "my_plugin.outputs:MyOutput"
```
