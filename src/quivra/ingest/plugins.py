import pathlib
from typing import cast

import polars as pl

from ..config import DatabaseSource, FileSource
from ..errors import ConfigError, RemoteSourceError
from ..log import logger
from .base import DataSourceDefinition, DataSourcePlugin
from .db import _read_database
from .json import _read_json_base, _read_json_remote
from .loaders import get_loader
from .registry import register_source
from .utils import _get_extension, _is_remote_path


@register_source
class DatabasePlugin:
    """Plugin for loading data from SQL databases."""

    def can_handle(self, source: DataSourceDefinition) -> bool:
        return isinstance(source, DatabaseSource)

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        source = cast(DatabaseSource, source)
        logger.info(f"Loading database source (alias: '{source.alias}')")
        return _read_database(source.connection_uri, source.query)


@register_source
class JsonPlugin:
    """Plugin for loading JSON files."""

    def can_handle(self, source: DataSourceDefinition) -> bool:
        if not isinstance(source, FileSource):
            return False
        return _get_extension(source.path) == ".json"

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        source = cast(FileSource, source)
        is_remote = _is_remote_path(source.path)

        # JSON loading requires eager read for both local and remote
        if is_remote:
            df_eager = _read_json_remote(source.path)
        else:
            df_eager = _read_json_base(source.path)
        return df_eager.lazy()


@register_source
class YamlPlugin:
    """Plugin for loading YAML files."""

    def can_handle(self, source: DataSourceDefinition) -> bool:
        if not isinstance(source, FileSource):
            return False
        return _get_extension(source.path) in [".yaml", ".yml"]

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        from .yaml import read_yaml  # Lazy import

        source = cast(FileSource, source)
        df_eager = read_yaml(source.path)
        return df_eager.lazy()


@register_source
class XmlPlugin:
    """Plugin for loading XML files."""

    def can_handle(self, source: DataSourceDefinition) -> bool:
        if not isinstance(source, FileSource):
            return False
        return _get_extension(source.path) == ".xml"

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        from .xml import read_xml  # Lazy import

        source = cast(FileSource, source)
        xpath = getattr(source, "xpath", None)
        return read_xml(source.path, xpath=xpath)


@register_source
class SqliteFilePlugin:
    """Plugin for loading SQLite database files."""

    def can_handle(self, source: DataSourceDefinition) -> bool:
        if not isinstance(source, FileSource):
            return False
        return _get_extension(source.path) in [".db", ".sqlite", ".sqlite3"]

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        from .sqlite import read_sqlite  # Lazy import

        source = cast(FileSource, source)
        table = getattr(source, "table", None)
        query = getattr(source, "query", None)
        return read_sqlite(source.path, table=table, query=query)


@register_source
class TomlPlugin:
    """Plugin for loading TOML files."""

    def can_handle(self, source: DataSourceDefinition) -> bool:
        if not isinstance(source, FileSource):
            return False
        return _get_extension(source.path) == ".toml"

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        from .toml import read_toml  # Lazy import

        source = cast(FileSource, source)
        return read_toml(source.path)


@register_source
class GenericFilePlugin:
    """Plugin for loading other file formats supported by registered loaders."""

    def can_handle(self, source: DataSourceDefinition) -> bool:
        if not isinstance(source, FileSource):
            return False
        # If it's one of the types handled above, we should return False?
        # But since we register this last (or first?), the order matters.
        # The registry uses LIFO (last registered is checked first).
        # So if I register this *before* the specific ones, the specific ones will override.
        # Or if I register this *after*, it will catch everything.

        # Actually, this plugin should check if `get_loader` returns something.
        ext = _get_extension(source.path)
        return get_loader(ext) is not None

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        source = cast(FileSource, source)
        ext = _get_extension(source.path)
        loader = get_loader(ext)
        if not loader:
            raise ConfigError(f"No loader found for extension {ext}")

        is_remote = _is_remote_path(source.path)
        try:
            return loader(source.path)
        except Exception as remote_err:
            # Handle network/remote access errors specifically
            if is_remote:
                error_msg = f"Failed to load remote file: {source.path} (alias: '{source.alias}')"
                error_msg += f"\nError: {remote_err}"
                # ... (Error handling logic from core.py) ...
                raise RemoteSourceError(error_msg) from remote_err
            else:
                raise
