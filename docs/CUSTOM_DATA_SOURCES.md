# Custom data sources

HeldToSpec supports a plugin system for adding custom data sources. This allows you to ingest data from formats or systems not supported out-of-the-box (e.g., proprietary file formats, APIs, specialized databases).

## Overview

Data source plugins implement the `DataSourcePlugin` protocol and are registered with the `DataSourceRegistry`.

The core interface is:

```python
from typing import Protocol

import polars as pl

from heldtospec.ingest import DataSourceDefinition


class DataSourcePlugin(Protocol):
    def can_handle(self, source: DataSourceDefinition) -> bool:
        """Return True if this plugin can handle the given source definition."""
        ...

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        """Load data from the source into a Polars LazyFrame."""
        ...
```

## Creating a plugin

To create a custom data source plugin:

1.  Create a class that implements the `DataSourcePlugin` protocol.
2.  Decorate it with `@register_source` (if part of the codebase) or register it via entry points (for external packages).

### Example: custom API source

Suppose you want to load data from a REST API.

```python
import polars as pl
import requests
from heldtospec.ingest import DataSourcePlugin, register_source, DataSourceDefinition
from heldtospec.config import FileSource


@register_source
class MyApiPlugin:
    def can_handle(self, source: DataSourceDefinition) -> bool:
        # Check if it's a FileSource and the path starts with 'myapi://'
        if isinstance(source, FileSource):
            return source.path.startswith("myapi://")
        return False

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        # Parse the URL
        url = source.path.replace("myapi://", "https://api.example.com/")

        # Fetch data
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        data = response.json()

        # Convert to Polars DataFrame and then LazyFrame
        return pl.DataFrame(data).lazy()
```

## Registering via entry points

If you are distributing your plugin as a separate Python package, you can use `entry_points` in your `pyproject.toml` or `setup.py`.

**pyproject.toml**:

```toml
[project.entry-points."heldtospec.ingest"]
my_custom_source = "my_package.plugins:MyApiPlugin"
```

HeldToSpec will automatically discover and register plugins from the `heldtospec.ingest` group.

## Configuration

Plugins work with the existing `FileSource` or `DatabaseSource` configuration models.
-   `FileSource`: Use the `path` field to pass connection strings or identifiers (e.g., `s3://...`, `api://...`).
-   `DatabaseSource`: Use `connection_uri` and `query`.

## Built-in plugins

HeldToSpec comes with built-in plugins for:
-   CSV, TSV, Parquet, JSON, JSONL/NDJSON, Arrow/Feather, Avro, Excel, Delta
    Lake, and Apache Iceberg (via `GenericFilePlugin` and `loaders`)
-   JSON (specialized handling)
-   YAML, TOML, XML
-   SQLite
-   DuckDB
-   SQL databases (via ConnectorX)
