# src/quivra/ingest/__init__.py

import functools
import json
import os
import pathlib
from difflib import get_close_matches
from functools import lru_cache
from typing import Any, Dict, List, Optional, Set, Union, cast

import polars as pl

from ..config import DatabaseSource, FileSource
from ..errors import ConfigError, DataIngestError
from ..log import logger
from .loaders import get_loader

# Cache configuration: Use environment variable or default to 32 entries
# Set to 0 to disable caching entirely
CACHE_SIZE = int(os.environ.get("QUIVRA_FILE_CACHE_SIZE", "32"))


def _suggest_similar_files(
    missing_path: pathlib.Path, search_depth: int = 2
) -> list[str]:
    """Find similar files in parent directories to suggest alternatives.

    Args:
        missing_path: The path that was not found
        search_depth: How many parent directories to search (default: 2)

    Returns:
        List of similar file paths (up to 3 matches)
    """
    if not missing_path.parent.exists():
        return []

    # Get all files in the parent directory and subdirectories
    similar_files = []
    try:
        parent = missing_path.parent
        # Search current directory and up to search_depth parent directories
        for depth in range(search_depth + 1):
            search_dir = parent
            for _ in range(depth):
                if search_dir.parent == search_dir:  # Reached root
                    break
                search_dir = search_dir.parent

            if not search_dir.exists():
                continue

            # Get all files with similar extensions
            target_ext = missing_path.suffix.lower()
            candidates = []
            for item in search_dir.rglob(f"*{target_ext}" if target_ext else "*"):
                if item.is_file():
                    candidates.append(str(item))

            # Find close matches to the full path
            matches = get_close_matches(str(missing_path), candidates, n=3, cutoff=0.6)
            similar_files.extend(matches)

            if similar_files:
                break  # Stop searching if we found matches

    except (PermissionError, OSError):
        pass  # Silently fail if we can't search

    return similar_files[:3]  # Return up to 3 suggestions


def _validate_column_names(columns: list[str], file_alias: str) -> None:
    """Validate column names for duplicates and problematic characters.

    Args:
        columns: List of column names to validate
        file_alias: Alias of the file for error reporting

    Raises:
        DataIngestError: If duplicate columns or invalid characters found
    """
    if not columns:
        return

    # Check for duplicates
    seen = set()
    duplicates = []
    for col in columns:
        if col in seen:
            duplicates.append(col)
        seen.add(col)

    if duplicates:
        raise DataIngestError(
            f"File '{file_alias}' has duplicate column names: {duplicates}. "
            f"Column names must be unique."
        )

    # Check for problematic characters
    problematic = []
    for col in columns:
        # Check for special characters that might cause issues
        if any(char in col for char in ["\n", "\r", "\t", "\0"]) or col != col.strip():
            problematic.append(col)

    if problematic:
        logger.warning(
            f"File '{file_alias}' has columns with problematic characters "
            f"or whitespace: {problematic}. This may cause issues."
        )


@lru_cache(maxsize=CACHE_SIZE)
def _read_json_base(path_str: str) -> pl.DataFrame:
    """Reads and parses the base JSON file eagerly.

    Results are cached with LRU eviction to prevent unbounded memory growth.
    Cache size is configurable via QUIVRA_FILE_CACHE_SIZE environment variable.
    """
    logger.debug(f"Reading JSON base: {path_str}")
    p = pathlib.Path(path_str)
    try:
        raw_text = p.read_text(encoding="utf-8")
        data = json.loads(raw_text)
        if isinstance(data, list) and data and not isinstance(data[0], (dict, list)):
            logger.debug(
                f"JSON at {p} is a list of primitives. Loading into 'value' column."
            )
            # Ensure correct type hint for DataFrame constructor
            return pl.DataFrame({"value": data})
        if isinstance(data, dict):
            data = [data]  # Wrap single object in list
        # Let Polars infer schema initially, data_path will handle selection/nesting
        # Handle empty list case
        if not data:
            logger.warning(
                f"JSON file {p} loaded as empty list. Returning empty DataFrame."
            )
            return pl.DataFrame()
        return pl.DataFrame(data)
    except json.JSONDecodeError as e:
        raise DataIngestError(f"Failed to decode JSON from {p}: {e}") from e
    except Exception as e:
        raise DataIngestError(f"Error processing JSON file {p}: {e}") from e


def clear_file_cache() -> None:
    """Clear all file loading caches.

    This is useful in long-running processes or when you need to force
    reloading of files that may have changed on disk. Clears the LRU caches
    for _read_json_base and all registered loaders (CSV, Parquet, etc.).

    Example:
        >>> from quivra.ingest import clear_file_cache
        >>> clear_file_cache()  # Force reload on next file access
    """
    from .loaders import read_csv, read_parquet

    _read_json_base.cache_clear()
    read_csv.cache_clear()
    read_parquet.cache_clear()
    logger.debug("Cleared file loading caches")


def _apply_data_path(df: pl.DataFrame, data_path: str) -> pl.DataFrame:
    """Navigates nested data structure in an eager DataFrame based on a dot-path."""
    if df.is_empty():
        logger.warning(f"Cannot apply data_path '{data_path}' to empty DataFrame.")
        return df

    logger.debug(
        f"Applying data_path: '{data_path}' to DataFrame with schema: {df.schema}"
    )
    current_expr: pl.Expr = pl.struct(pl.all())

    path_parts = data_path.split(".")
    try:
        for part in path_parts:
            current_expr = current_expr.struct.field(part)

        final_col_name = path_parts[-1]
        # Use select_seq for eager execution
        df_nested = df.select(current_expr.alias(final_col_name))

        if final_col_name not in df_nested.columns:
            logger.warning(
                f"Data path '{data_path}' resulted in missing column '{final_col_name}'. Returning original frame."
            )
            return df  # Return original if path is invalid

        df_result = df_nested
        final_col_type = df_result.schema[final_col_name]

        # Handle List of Structs
        if isinstance(final_col_type, pl.List) and isinstance(
            final_col_type.inner, pl.Struct
        ):
            logger.debug(
                f"Exploding list of structs in column '{final_col_name}' from data_path."
            )
            # Explode works on eager frames
            df_exploded = df_result.explode(final_col_name)

            # Check if the column still exists and is a struct after exploding
            if final_col_name in df_exploded.columns and isinstance(
                df_exploded.schema[final_col_name], pl.Struct
            ):
                struct_type = cast(pl.Struct, df_exploded.schema[final_col_name])
                if struct_type.fields:  # Check if struct is not empty
                    df_result = df_exploded.unnest(final_col_name)
                else:  # Drop empty struct column
                    df_result = df_exploded.drop(final_col_name)
            else:
                # If column is gone or not a struct after explode (e.g., all nulls exploded)
                df_result = df_exploded

        # Handle single Struct
        elif isinstance(final_col_type, pl.Struct):
            logger.debug(f"Column '{final_col_name}' is a struct. Unnesting.")
            if final_col_type.fields:  # Check if struct is not empty
                df_result = df_result.unnest(final_col_name)
            else:  # Drop empty struct column
                df_result = df_result.drop(final_col_name)

        return df_result

    except Exception as e:
        logger.error(
            f"Failed to apply data_path '{data_path}'. Error: {e}", exc_info=True
        )
        logger.warning(
            f"Returning original frame for alias due to error in data_path '{data_path}'."
        )
        return df


def _safe_json_loads(json_string: str | None) -> dict[str, Any] | None:
    """Safely parse a JSON string, returning dict on success, None on error."""
    if json_string is None:
        return None
    try:
        loaded = json.loads(json_string)
        return loaded if isinstance(loaded, dict) else None
    except (json.JSONDecodeError, TypeError):
        return None


def _is_remote_path(path_str: str) -> bool:
    """Checks if the path is a remote URL (s3://, http://, https://)."""
    return path_str.startswith(("s3://", "http://", "https://", "gs://", "abfs://"))


def _get_extension(path_str: str) -> str:
    """Extracts the file extension from a path, handling URL query parameters."""
    # Remove query parameters if present
    clean_path = path_str.split("?")[0]
    return pathlib.Path(clean_path).suffix.lower()


def _read_database(connection_uri: str, query: str) -> pl.LazyFrame:
    """Reads from a database using Polars read_database_uri."""
    logger.debug(
        f"Reading from database: {connection_uri.split('@')[-1]}"
    )  # Log safe part of URI
    try:
        # read_database_uri is typically eager, so we wrap in lazy()
        # Note: This requires connectorx or adbc installed
        df = pl.read_database_uri(query=query, uri=connection_uri)
        return df.lazy()
    except Exception as e:
        raise DataIngestError(f"Database read failed: {e}") from e


def load_source(source: FileSource | DatabaseSource) -> pl.LazyFrame:
    """Loads, processes (select, rename, filter, normalize), and returns a LazyFrame."""
    logger.info(f"Loading source (alias: '{source.alias}')")

    lf: pl.LazyFrame | None = None

    try:
        # --- Initial Load ---
        if isinstance(source, DatabaseSource):
            lf = _read_database(source.connection_uri, source.query)
        elif isinstance(source, FileSource):
            fs = source  # Type alias for clarity
            logger.info(f"Loading file from path: '{fs.path}'")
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

            if file_suffix == ".json":
                # JSON loading currently requires eager read, which might not work well for remote
                # unless we use fsspec or similar. For now, assume local for JSON or implement remote fetch.
                if is_remote:
                    raise ConfigError(
                        f"Remote JSON loading is not supported for: {fs.path}. "
                        "Use a local JSON file or convert to CSV/Parquet for remote sources."
                    )

                df_eager = _read_json_base(str(file_path))
                if fs.data_path:
                    df_eager = _apply_data_path(df_eager, fs.data_path)
                lf = df_eager.lazy()
            else:
                loader = get_loader(file_suffix)
                if loader:
                    # Polars handles remote URLs for CSV and Parquet automatically
                    lf = loader(fs.path)
                else:
                    raise ConfigError(
                        f"Unsupported file type '{file_suffix}' for: {fs.path} (alias: '{fs.alias}')"
                    )
        else:
            raise ConfigError(f"Unknown source type: {type(source)}")

        if lf is None:
            raise DataIngestError(
                f"Internal error: LazyFrame is None after initial load for '{source.alias}'."
            )

        original_schema = lf.collect_schema()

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

        # --- JSON Column Normalization (FileSource only) ---
        if isinstance(source, FileSource) and source.json_columns_to_normalize:
            fs = source
            logger.debug(
                f"Alias '{fs.alias}': Normalizing JSON columns: {fs.json_columns_to_normalize}"
            )
            if lf is None:
                raise DataIngestError(
                    "LazyFrame became None unexpectedly before JSON normalization."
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
            logger.debug(f"  Using '{join_key_col}' as join key for normalization.")

            # Identify valid JSON string columns to process
            original_cols_to_drop_after_norm: list[str] = []
            cols_for_parsing_selection: list[str] = [join_key_col]
            if fs.json_columns_to_normalize:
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
                    # Collect only necessary columns eagerly
                    df_to_parse = lf.select(cols_for_parsing_selection).collect()

                    all_normalized_data = []
                    all_join_keys = []
                    all_discovered_keys: set[str] = set()  # Store union of keys

                    # Iterate through rows to parse JSON and collect keys
                    for record in df_to_parse.iter_rows(named=True):
                        join_key_value = record[join_key_col]
                        # Process the first valid JSON column found (or extend to handle multiple per row if needed)
                        parsed_dict = None
                        for json_col_name in original_cols_to_drop_after_norm:
                            json_string = record.get(json_col_name)
                            parsed_dict = _safe_json_loads(json_string)
                            if parsed_dict:
                                break  # Process first valid JSON string per row for now
                        # Store parsed data and associated join key
                        if parsed_dict:
                            all_normalized_data.append(parsed_dict)
                            all_join_keys.append(join_key_value)
                            all_discovered_keys.update(parsed_dict.keys())
                        else:
                            # Append an empty dict or placeholder if no valid JSON found for a row?
                            # This ensures the join key list matches the data list length.
                            # Or filter the join keys later. Let's filter.
                            pass  # Skip rows with no valid JSON in specified columns

                    if not all_normalized_data:
                        logger.warning(
                            f"  No valid JSON objects found in columns {original_cols_to_drop_after_norm} after parsing."
                        )
                        lf = lf.drop(original_cols_to_drop_after_norm)
                    else:
                        # Create schema with all discovered keys, defaulting to Unknown type
                        # Polars will infer types, but Unknown allows missing values gracefully
                        schema_for_norm = {
                            key: pl.Unknown for key in all_discovered_keys
                        }
                        logger.debug(
                            f"  Creating DataFrame from parsed JSON with union schema: {list(all_discovered_keys)}"
                        )

                        normalized_df_eager = pl.DataFrame(
                            all_normalized_data,
                            schema=schema_for_norm,  # Apply the union schema
                            # Consider strict=False if type inference issues arise
                        )

                        # Create a DataFrame with just the join keys corresponding to the parsed data
                        keys_df = pl.DataFrame({join_key_col: all_join_keys})

                        # Combine keys and normalized data
                        normalized_df_with_key = pl.concat(
                            [keys_df, normalized_df_eager], how="horizontal"
                        )

                        # Drop original JSON string columns and join the normalized data
                        lf = lf.drop(original_cols_to_drop_after_norm)
                        lf = lf.join(
                            normalized_df_with_key.lazy(), on=join_key_col, how="left"
                        )
                        logger.debug(
                            f"  Joined normalized columns back using key '{join_key_col}'."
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

        # --- Row Filtering (FileSource only) ---
        if isinstance(source, FileSource) and source.row_query:
            fs = source
            if lf is None:
                raise DataIngestError(
                    "LazyFrame became None unexpectedly before row query."
                )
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
            and source.cols != "None"
            and (isinstance(source.cols, list) and source.cols)
        ):
            logger.warning(
                f"Alias '{source.alias}': Resulted in empty schema (cols spec: {source.cols})."
            )

        logger.debug(
            f"Alias '{source.alias}': Loaded successfully. Schema: {final_schema}"
        )
        return lf

    except FileNotFoundError:
        raise
    except ConfigError:
        raise
    except Exception as e:
        raise DataIngestError(f"Failed to load source '{source.alias}': {e}") from e


# Alias for backward compatibility
load_file = load_source
