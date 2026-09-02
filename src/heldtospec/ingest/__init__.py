"""
Data ingestion system for HeldToSpec.

Provides capabilities for loading data from various sources (CSV, Parquet, JSON, Database)
into Polars LazyFrames, handling schema inference, caching, and common protocols.
"""

from .base import DataSourceDefinition, DataSourcePlugin
from .cache import SCHEMA_CACHE, clear_file_cache
from .core import load_source
from .loaders import get_loader, list_supported_extensions, register_loader
from .plugins import (
    DatabasePlugin,
    DuckDBFilePlugin,
    GenericFilePlugin,
    JsonPlugin,
    SqliteFilePlugin,
    TomlPlugin,
    XmlPlugin,
    YamlPlugin,
)
from .registry import DataSourceRegistry, register_source, registry

__all__ = [
    "load_source",
    "clear_file_cache",
    "SCHEMA_CACHE",
    "register_loader",
    "get_loader",
    "list_supported_extensions",
    "DataSourcePlugin",
    "DataSourceDefinition",
    "DataSourceRegistry",
    "registry",
    "register_source",
    "DatabasePlugin",
    "DuckDBFilePlugin",
    "GenericFilePlugin",
    "JsonPlugin",
    "SqliteFilePlugin",
    "TomlPlugin",
    "XmlPlugin",
    "YamlPlugin",
]
