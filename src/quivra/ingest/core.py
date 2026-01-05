import pathlib
from typing import Any, cast

import polars as pl
from polars.exceptions import PolarsError

from ..cancellation import CancellationToken
from ..config import DatabaseSource, FileSource
from ..errors import ConfigError, DataIngestError, RemoteSourceError
from ..log import logger
from ..progress import ProgressCallback
from ..timeout import NullTimeoutContext, TimeoutContext

# Import loaders to trigger registration
from . import (
    arrow,
    avro,
    csv,
    delta,
    excel,
    iceberg,
    jsonl,
    parquet,
    sqlite,
    toml,
    tsv,
    xml,
)
from .cache import SCHEMA_CACHE
from .db import _read_database
from .json import _read_json_base, _read_json_remote
from .loaders import get_loader
from .utils import (
    _apply_data_path,
    _get_extension,
    _is_remote_path,
    _safe_json_loads,
    _suggest_similar_files,
    _validate_column_names,
)


def load_source(
    source: FileSource | DatabaseSource,
    *,
    cancellation_token: CancellationToken | None = None,
    on_progress: ProgressCallback | None = None,
    timeout_ctx: TimeoutContext | NullTimeoutContext | None = None,
) -> pl.LazyFrame:
    """Loads, processes (select, rename, filter, normalize), and returns a LazyFrame.

    Args:
        source: The file or database source configuration
        cancellation_token: Optional token to check for cancellation requests
        on_progress: Optional callback for progress updates (current, total)
        timeout_ctx: Optional timeout context for time-limiting the operation

    Returns:
        A Polars LazyFrame with the loaded and processed data
    """
    # Check for early cancellation
    if cancellation_token is not None:
        cancellation_token.raise_if_cancelled()

    # Check for timeout
    if timeout_ctx is not None:
        timeout_ctx.check()

    lf: pl.LazyFrame | None = None

    if isinstance(source, DatabaseSource):
        logger.info(f"Loading database source (alias: '{source.alias}')")
        lf = _read_database(source.connection_uri, source.query)

    elif isinstance(source, FileSource):
        fs = source
        logger.info(f"Loading file (alias: '{fs.alias}') from path: '{fs.path}'")

        is_remote = _is_remote_path(fs.path)
        file_path = pathlib.Path(fs.path)

        if not is_remote:
            if not file_path.exists():
                suggestions = _suggest_similar_files(file_path)
                error_msg = f"File not found: {file_path} (alias: '{fs.alias}')"
                if suggestions:
                    error_msg += "\n\nDid you mean one of these?\n  " + "\n  ".join(
                        suggestions
                    )
                raise FileNotFoundError(error_msg)
            if not file_path.is_file():
                raise FileNotFoundError(
                    f"Path is not a file: {file_path} (alias: '{fs.alias}')"
                )

        file_suffix = _get_extension(fs.path)

        try:
            # --- Initial Load ---
            if file_suffix == ".json":
                # JSON loading requires eager read for both local and remote
                if is_remote:
                    df_eager = _read_json_remote(fs.path)
                else:
                    df_eager = _read_json_base(str(file_path))
                lf = df_eager.lazy()

            elif file_suffix in [".yaml", ".yml"]:
                from .yaml import read_yaml

                df_eager = read_yaml(fs.path)
                lf = df_eager.lazy()

            elif file_suffix == ".xml":
                from .xml import read_xml

                xpath = getattr(fs, "xpath", None)
                lf = read_xml(fs.path, xpath=xpath)

            elif file_suffix in [".db", ".sqlite", ".sqlite3"]:
                from .sqlite import read_sqlite

                table = getattr(fs, "table", None)
                query = getattr(fs, "query", None)
                lf = read_sqlite(fs.path, table=table, query=query)

            elif file_suffix == ".toml":
                from .toml import read_toml

                lf = read_toml(fs.path)

            else:
                loader = get_loader(file_suffix)
                if loader:
                    # Polars handles remote URLs for CSV and Parquet automatically
                    try:
                        lf = loader(fs.path)
                    except Exception as remote_err:
                        # Handle network/remote access errors specifically
                        if is_remote:
                            error_msg = f"Failed to load remote file: {fs.path} (alias: '{fs.alias}')"
                            error_msg += f"\nError: {remote_err}"

                            # Add helpful retry guidance based on error type
                            error_str = str(remote_err).lower()
                            if "timeout" in error_str or "timed out" in error_str:
                                error_msg += "\n\nRetry suggestions:"
                                error_msg += "\n  - Check your network connection"
                                error_msg += (
                                    "\n  - The remote server may be slow or overloaded"
                                )
                                error_msg += "\n  - Consider increasing timeout settings if available"
                            elif "403" in error_str or "forbidden" in error_str:
                                error_msg += "\n\nAuthentication issue detected:"
                                error_msg += "\n  - Verify you have permission to access this resource"
                                error_msg += "\n  - Check if authentication credentials are properly configured"
                                error_msg += "\n  - For S3: verify AWS credentials and bucket permissions"
                            elif "404" in error_str or "not found" in error_str:
                                error_msg += "\n\nResource not found:"
                                error_msg += "\n  - Verify the URL is correct"
                                error_msg += "\n  - Check if the file still exists at the remote location"
                                error_msg += "\n  - Ensure the path doesn't require authentication"
                            elif "connection" in error_str or "network" in error_str:
                                error_msg += "\n\nNetwork connectivity issue:"
                                error_msg += "\n  - Check your internet connection"
                                error_msg += "\n  - Verify firewall settings aren't blocking the request"
                                error_msg += "\n  - Try accessing the URL in a browser to test connectivity"
                            else:
                                error_msg += "\n\nTroubleshooting tips:"
                                error_msg += "\n  - Verify the URL is accessible"
                                error_msg += "\n  - Check if authentication/credentials are needed"
                                error_msg += "\n  - Try downloading the file manually to test access"

                            raise RemoteSourceError(error_msg) from remote_err
                        else:
                            # Re-raise for local files
                            raise
                else:
                    raise ConfigError(
                        f"Unsupported file type '{file_suffix}' for: {fs.path} (alias: '{fs.alias}')"
                    )

            # --- Apply Data Path (if applicable) ---
            if lf is not None and fs.data_path:
                lf = _apply_data_path(lf, fs.data_path)

        except FileNotFoundError:
            raise
        except ConfigError:
            raise
        except DataIngestError:
            raise
        except PolarsError as e:
            raise DataIngestError(
                f"Polars error processing {fs.path} ('{fs.alias}'): {e}"
            ) from e
        except Exception as e:
            raise DataIngestError(
                f"Unexpected error loading {fs.path} ('{fs.alias}'): {e}"
            ) from e

    else:
        raise ConfigError(f"Unknown source type: {type(source)}")

    if lf is None:
        raise DataIngestError(
            f"Internal error: LazyFrame is None after initial load for '{source.alias}'."
        )

    original_schema = lf.collect_schema()

    # Cache schema for CSV files (FileSource only)
    if isinstance(source, FileSource):
        fs = source
        file_suffix = _get_extension(fs.path)
        is_remote = _is_remote_path(fs.path)
        if file_suffix == ".csv" and not is_remote:
            SCHEMA_CACHE.save(fs.path, original_schema)

    # --- Column Name Validation ---
    _validate_column_names(list(original_schema.names()), source.alias)

    # --- Column Selection ---
    if source.cols != "All":
        if source.cols == "None":
            return pl.LazyFrame()  # Empty frame
        cols_to_select = source.cols if isinstance(source.cols, list) else []
        if not cols_to_select:
            logger.warning(
                f"No columns specified for selection in alias '{source.alias}'. Selecting all."
            )
        else:
            valid_cols = [c for c in cols_to_select if c in original_schema]
            if len(valid_cols) < len(cols_to_select):
                missing = set(cols_to_select) - set(valid_cols)
                logger.warning(
                    f"Alias '{source.alias}': Specified columns not found: {missing}. Selecting available: {valid_cols}"
                )
            if not valid_cols:
                logger.warning(
                    f"Alias '{source.alias}': No valid columns found for selection spec: {cols_to_select}. Returning empty frame."
                )
                return pl.LazyFrame()
            lf = lf.select(valid_cols)

    # --- Column Renaming ---
    if source.rename:
        lf = lf.rename(source.rename)

    # --- FileSource Specific Processing ---
    if isinstance(source, FileSource):
        fs = source
        # --- JSON Column Normalization ---
        if fs.json_columns_to_normalize:
            logger.debug(
                f"Alias '{fs.alias}': Normalizing JSON columns: {fs.json_columns_to_normalize}"
            )

            current_schema_after_select_rename = lf.collect_schema()
            potential_keys = list(current_schema_after_select_rename.keys())
            if not potential_keys:
                raise DataIngestError(
                    f"Cannot normalize JSON in alias '{fs.alias}': DataFrame has no columns."
                )

            # Determine join key
            join_key_col = potential_keys[0]
            for key_candidate in ["id", "record_id", "key"]:
                if key_candidate in potential_keys:
                    join_key_col = key_candidate
                    break

            original_cols_to_drop_after_norm: list[str] = []
            cols_for_parsing_selection: list[str] = [join_key_col]
            for col_name_to_norm in fs.json_columns_to_normalize:
                if col_name_to_norm in current_schema_after_select_rename:
                    if (
                        current_schema_after_select_rename[col_name_to_norm]
                        == pl.String
                    ):
                        cols_for_parsing_selection.append(col_name_to_norm)
                        original_cols_to_drop_after_norm.append(col_name_to_norm)
                    else:
                        logger.warning(
                            f"  Column '{col_name_to_norm}' for JSON normalization is not String type. Skipping."
                        )
                else:
                    logger.warning(
                        f"  Column '{col_name_to_norm}' for JSON normalization not found. Skipping."
                    )

            if original_cols_to_drop_after_norm:
                try:
                    df_to_parse = lf.select(cols_for_parsing_selection).collect()
                    all_normalized_data = []
                    all_join_keys = []
                    all_discovered_keys: set[str] = set()

                    for record in df_to_parse.iter_rows(named=True):
                        join_key_value = record[join_key_col]
                        parsed_dict = None
                        for json_col_name in original_cols_to_drop_after_norm:
                            json_string = record.get(json_col_name)
                            parsed_dict = _safe_json_loads(json_string)
                            if parsed_dict:
                                break
                        if parsed_dict:
                            all_normalized_data.append(parsed_dict)
                            all_join_keys.append(join_key_value)
                            all_discovered_keys.update(parsed_dict.keys())

                    if not all_normalized_data:
                        logger.warning(
                            f"  No valid JSON objects found in columns {original_cols_to_drop_after_norm} after parsing."
                        )
                        lf = lf.drop(original_cols_to_drop_after_norm)
                    else:
                        schema_for_norm = {
                            key: pl.Unknown for key in all_discovered_keys
                        }
                        normalized_df_eager = pl.DataFrame(
                            all_normalized_data,
                            schema=schema_for_norm,
                        )
                        keys_df = pl.DataFrame({join_key_col: all_join_keys})
                        normalized_df_with_key = pl.concat(
                            [keys_df, normalized_df_eager], how="horizontal"
                        )
                        lf = lf.drop(original_cols_to_drop_after_norm)
                        lf = lf.join(
                            normalized_df_with_key.lazy(), on=join_key_col, how="left"
                        )

                except Exception as e:
                    logger.error(
                        f"Error during JSON normalization for alias '{fs.alias}': {e}",
                        exc_info=True,
                    )
                    if original_cols_to_drop_after_norm:
                        try:
                            lf = lf.drop(original_cols_to_drop_after_norm)
                        except Exception as drop_e:
                            logger.error(
                                f"Failed to drop columns after normalization error: {drop_e}"
                            )

        # --- Row Filtering ---
        if fs.row_query:
            lf = lf.filter(pl.sql_expr(fs.row_query))

    # --- Final Checks ---
    if lf is None:
        raise DataIngestError(
            "LazyFrame became None unexpectedly at end of processing."
        )
    final_schema = lf.collect_schema()
    if (
        not final_schema
        and cast(Any, source.cols) != "None"
        and (isinstance(source.cols, list) and source.cols)
    ):
        logger.warning(
            f"Alias '{source.alias}': Resulted in empty schema (cols spec: {source.cols})."
        )

    logger.debug(f"Alias '{source.alias}': Loaded successfully. Schema: {final_schema}")
    return lf
