import inspect
from typing import ClassVar, cast

import polars as pl

from ..config import DatabaseSource, FileSource
from ..errors import ConfigError, RemoteSourceError
from ..log import logger
from .base import DataSourceDefinition
from .db import _read_database
from .json import _read_json_base, _read_json_remote
from .json_streaming import (
    is_streaming_available,
    should_use_streaming,
    stream_json_remote,
    stream_json_to_lazyframe,
)
from .loaders import get_loader
from .registry import register_source
from .remote_guard import check_remote_source
from .utils import _get_extension, _is_remote_path


@register_source
class GenericFilePlugin:
    """Plugin for loading other file formats supported by registered loaders."""

    def can_handle(self, source: DataSourceDefinition) -> bool:
        if not isinstance(source, FileSource):
            return False

        ext = _get_extension(source.path)
        return get_loader(ext) is not None

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        source = cast(FileSource, source)
        ext = _get_extension(source.path)
        loader = get_loader(ext)
        if not loader:
            raise ConfigError(f"No loader found for extension {ext}")

        # Prepare columns argument
        cols_arg: tuple[str, ...] | None = None
        if source.cols != "All" and isinstance(source.cols, list):
            cols_arg = tuple(source.cols)

        is_remote = _is_remote_path(source.path)
        if is_remote:
            check_remote_source(source.path, ext)
        try:
            try:
                inspect.signature(loader).bind(source.path, columns=cols_arg)
            except (TypeError, ValueError):
                # Preserve compatibility with external path-only loaders, but
                # decide from the signature rather than catching TypeError from
                # inside the loader and executing it a second time.
                logger.debug(
                    "Loader for '%s' does not accept 'columns' argument. Falling back to path-only call.",
                    ext,
                )
                return loader(source.path)
            return loader(source.path, columns=cols_arg)
        except Exception as remote_err:
            if is_remote:
                error_msg = f"Failed to load remote file: {source.path} (alias: '{source.alias}')"
                error_msg += f"\nError: {remote_err}"
                raise RemoteSourceError(error_msg) from remote_err
            else:
                raise


@register_source
class DatabasePlugin:
    """Plugin for loading data from SQL databases."""

    def can_handle(self, source: DataSourceDefinition) -> bool:
        return isinstance(source, DatabaseSource)

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        source = cast(DatabaseSource, source)
        logger.info(f"Loading database source (alias: '{source.alias}')")

        cols_to_select = source.cols if isinstance(source.cols, list) else None

        return _read_database(
            source.connection_uri,
            source.query,
            row_filter=source.row_filter,
            cols=cols_to_select,
        )


@register_source
class JsonPlugin:
    """Plugin for loading JSON files.

    Supports two modes:
    1. Eager loading (default): Loads entire file into memory using json.loads()
    2. Streaming (ijson): Memory-efficient streaming for large files

    Streaming is automatically used when:
    - json_prefix is specified in the FileSource config, OR
    - File size exceeds HELDTOSPEC_JSON_STREAMING_THRESHOLD (default: 100MB)

    Streaming requires: pip install heldtospec[streaming]
    """

    #: Declared rather than buried in `can_handle`, so
    #: `list_supported_extensions()` can report it. It could not before:
    #: `heldtospec plugins list --loaders` listed 22 extensions and omitted
    #: `.json`, `.yaml` and `.yml`, all three of which load fine - so a user
    #: checking whether heldtospec reads JSON was told it does not.
    extensions: ClassVar[tuple[str, ...]] = (".json",)

    def can_handle(self, source: DataSourceDefinition) -> bool:
        if not isinstance(source, FileSource):
            return False
        return _get_extension(source.path) in self.extensions

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        source = cast(FileSource, source)
        is_remote = _is_remote_path(source.path)
        if is_remote:
            check_remote_source(source.path, _get_extension(source.path))
        json_prefix = getattr(source, "json_prefix", None)

        # Do not push down column selection if data_path is used (data is nested)
        has_data_path = bool(getattr(source, "data_path", None))

        if (
            source.cols == "All"
            or source.cols == "None"
            or not source.cols
            or has_data_path
        ):
            columns = None
        else:
            columns = tuple(source.cols)

        # Check if we should use streaming mode
        if json_prefix or should_use_streaming(source.path, json_prefix):
            if not is_streaming_available():
                if json_prefix:
                    # User explicitly requested streaming but ijson not installed
                    raise ConfigError(
                        f"json_prefix specified for '{source.alias}' but ijson is not installed. "
                        "Install with: pip install heldtospec[streaming]"
                    )
                # Fall through to eager mode for auto-detected large files
                logger.warning(
                    f"Large JSON file detected for '{source.alias}' but ijson not installed. "
                    "Using eager loading (may cause high memory usage). "
                    "For better performance: pip install heldtospec[streaming]"
                )
            else:
                # Use streaming mode
                if not json_prefix:
                    # Try to infer the prefix for large files
                    from .json_streaming import infer_json_prefix

                    json_prefix = infer_json_prefix(source.path)
                    if not json_prefix:
                        logger.warning(
                            f"Could not infer json_prefix for '{source.alias}'. "
                            "Falling back to eager loading. "
                            "Specify json_prefix in config for streaming."
                        )
                    else:
                        logger.info(
                            f"Auto-detected json_prefix: '{json_prefix}' for '{source.alias}'"
                        )

                if json_prefix:
                    if is_remote:
                        return stream_json_remote(
                            source.path, json_prefix, columns=columns
                        )
                    else:
                        return stream_json_to_lazyframe(
                            source.path, json_prefix, columns=columns
                        )

        # Eager loading (default for small files or when streaming unavailable)
        if is_remote:
            df_eager = _read_json_remote(source.path, columns=columns)
        else:
            df_eager = _read_json_base(source.path, columns=columns)
        return df_eager.lazy()


@register_source
class YamlPlugin:
    """Plugin for loading YAML files."""

    extensions: ClassVar[tuple[str, ...]] = (".yaml", ".yml")

    def can_handle(self, source: DataSourceDefinition) -> bool:
        if not isinstance(source, FileSource):
            return False
        return _get_extension(source.path) in self.extensions

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        from .yaml import read_yaml  # Lazy import

        source = cast(FileSource, source)
        if source.cols == "All" or source.cols == "None" or not source.cols:
            columns = None
        else:
            columns = tuple(source.cols)
        df_eager = read_yaml(source.path, columns=columns)
        return df_eager.lazy()


@register_source
class XmlPlugin:
    """Plugin for loading XML files."""

    extensions: ClassVar[tuple[str, ...]] = (".xml",)

    def can_handle(self, source: DataSourceDefinition) -> bool:
        if not isinstance(source, FileSource):
            return False
        return _get_extension(source.path) in self.extensions

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        from .xml import read_xml  # Lazy import

        source = cast(FileSource, source)
        xpath = getattr(source, "xpath", None)
        return read_xml(source.path, xpath=xpath)


@register_source
class SqliteFilePlugin:
    """Plugin for loading SQLite database files."""

    extensions: ClassVar[tuple[str, ...]] = (".db", ".sqlite", ".sqlite3")

    def can_handle(self, source: DataSourceDefinition) -> bool:
        if not isinstance(source, FileSource):
            return False
        extension = _get_extension(source.path)
        if extension in {".sqlite", ".sqlite3"}:
            return True
        if extension != ".db":
            return False

        # `.db` is shared by SQLite and DuckDB. The low-level loader registry
        # already distinguishes them by header, but normal `load_source()`
        # resolves a source plugin first. This plugin used to claim every
        # `.db`, so the detector was bypassed and DuckDB files were sent to
        # sqlite3/ConnectorX. DuckDBFilePlugin is checked first (LIFO registry
        # order); only claim the SQLite case here.
        from .duckdb import _is_duckdb_file

        return not _is_duckdb_file(source.path)

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        from .sqlite import read_sqlite  # Lazy import

        source = cast(FileSource, source)
        table = getattr(source, "table", None)
        query = getattr(source, "query", None)
        # Use row_filter if available
        row_filter = getattr(source, "row_filter", None)
        return read_sqlite(source.path, table=table, query=query, row_filter=row_filter)


@register_source
class DuckDBFilePlugin:
    """Plugin for loading DuckDB database files."""

    def can_handle(self, source: DataSourceDefinition) -> bool:
        if not isinstance(source, FileSource):
            return False
        extension = _get_extension(source.path)
        if extension == ".duckdb":
            return True
        if extension != ".db":
            return False

        from .duckdb import _is_duckdb_file

        return _is_duckdb_file(source.path)

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        from .duckdb import read_duckdb  # Lazy import

        source = cast(FileSource, source)
        table = getattr(source, "table", None)
        query = getattr(source, "query", None)
        return read_duckdb(source.path, table=table, query=query)


@register_source
class TomlPlugin:
    """Plugin for loading TOML files."""

    extensions: ClassVar[tuple[str, ...]] = (".toml",)

    def can_handle(self, source: DataSourceDefinition) -> bool:
        if not isinstance(source, FileSource):
            return False
        return _get_extension(source.path) in self.extensions

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        from .toml import read_toml  # Lazy import

        source = cast(FileSource, source)
        return read_toml(source.path)
