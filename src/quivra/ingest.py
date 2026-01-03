# src/quivra/ingest.py

import functools
import json
import os
import pathlib
from difflib import get_close_matches
from functools import lru_cache
from typing import Any, Dict, List, Optional, Set, cast

import polars as pl

from .config import FileSource
from .errors import ConfigError, DataIngestError, RemoteSourceError
from .log import logger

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
def _read_csv(path_str: str) -> pl.LazyFrame:
    """Reads a CSV file lazily using Polars scan_csv.

    Results are cached with LRU eviction to prevent unbounded memory growth.
    Cache size is configurable via QUIVRA_FILE_CACHE_SIZE environment variable.
    """
    logger.debug(f"Reading CSV: {path_str}")
    # Increase infer_schema_length for better type detection if needed
    # ignore_errors=True can hide issues, consider removing or making configurable
    return pl.scan_csv(path_str, infer_schema_length=1000, ignore_errors=False)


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


@lru_cache(maxsize=CACHE_SIZE)
def _read_json_remote(path_str: str) -> pl.DataFrame:
    """Reads and parses JSON from a remote path (http://, https://, s3://, etc.) eagerly.

    Uses fsspec to fetch remote files. Results are cached with LRU eviction.
    Cache size is configurable via QUIVRA_FILE_CACHE_SIZE environment variable.
    """
    logger.debug(f"Reading remote JSON: {path_str}")
    try:
        import fsspec
    except ImportError as e:
        raise DataIngestError(
            "fsspec is required for remote file access. Install with: pip install fsspec"
        ) from e

    try:
        with fsspec.open(path_str, "r", encoding="utf-8") as f:
            raw_text = f.read()
        data = json.loads(raw_text)

        # Same logic as _read_json_base for consistency
        if isinstance(data, list) and data and not isinstance(data[0], (dict, list)):
            logger.debug(
                f"Remote JSON at {path_str} is a list of primitives. Loading into 'value' column."
            )
            return pl.DataFrame({"value": data})
        if isinstance(data, dict):
            data = [data]  # Wrap single object in list
        if not data:
            logger.warning(
                f"Remote JSON file {path_str} loaded as empty list. Returning empty DataFrame."
            )
            return pl.DataFrame()
        return pl.DataFrame(data)
    except json.JSONDecodeError as e:
        raise DataIngestError(
            f"Failed to decode JSON from remote source {path_str}: {e}"
        ) from e
    except FileNotFoundError as e:
        raise RemoteSourceError(
            f"Remote JSON file not found: {path_str}. "
            "Check the URL and ensure the file exists. "
            "For S3, verify bucket permissions and credentials (AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY)."
        ) from e
    except Exception as e:
        error_msg = f"Error loading remote JSON from {path_str}: {e}"
        # Provide hints based on error type
        if "timeout" in str(e).lower() or "timed out" in str(e).lower():
            error_msg += "\n\nNetwork timeout occurred. Check your connection or try again later."
        elif "401" in str(e) or "403" in str(e) or "unauthorized" in str(e).lower():
            error_msg += (
                "\n\nAuthentication error. For S3, set AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY. "
                "For HTTP, ensure proper authentication headers or credentials."
            )
        elif "connection" in str(e).lower():
            error_msg += (
                "\n\nConnection failed. Check the URL and your network connection."
            )
        raise RemoteSourceError(error_msg) from e


@lru_cache(maxsize=CACHE_SIZE)
def _read_parquet(path_str: str) -> pl.LazyFrame:
    """Reads a Parquet file lazily using Polars scan_parquet.

    Results are cached with LRU eviction to prevent unbounded memory growth.
    Cache size is configurable via QUIVRA_FILE_CACHE_SIZE environment variable.
    """
    logger.debug(f"Reading Parquet: {path_str}")
    return pl.scan_parquet(path_str)


def clear_file_cache() -> None:
    """Clear all file loading caches.

    This is useful in long-running processes or when you need to force
    reloading of files that may have changed on disk. Clears the LRU caches
    for _read_csv, _read_json_base, and _read_parquet.

    Example:
        >>> from quivra.ingest import clear_file_cache
        >>> clear_file_cache()  # Force reload on next file access
    """
    _read_csv.cache_clear()
    _read_json_base.cache_clear()
    _read_parquet.cache_clear()
    logger.debug("Cleared file loading caches")


_LOADERS = {
    ".csv": _read_csv,
    ".parquet": _read_parquet,
    ".pq": _read_parquet,
    ".parq": _read_parquet,
}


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


def load_file(fs: FileSource) -> pl.LazyFrame:
    """Loads, processes (select, rename, filter, normalize), and returns a LazyFrame."""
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
    lf: pl.LazyFrame | None = None

    try:
        # --- Initial Load ---
        if file_suffix == ".json":
            # JSON loading requires eager read for both local and remote
            if is_remote:
                df_eager = _read_json_remote(fs.path)
            else:
                df_eager = _read_json_base(str(file_path))

            if fs.data_path:
                df_eager = _apply_data_path(df_eager, fs.data_path)
            lf = df_eager.lazy()
        elif file_suffix in _LOADERS:
            # Polars handles remote URLs for CSV and Parquet automatically
            try:
                lf = _LOADERS[file_suffix](fs.path)
            except Exception as remote_err:
                # Handle network/remote access errors specifically
                if is_remote:
                    error_msg = (
                        f"Failed to load remote file: {fs.path} (alias: '{fs.alias}')"
                    )
                    error_msg += f"\nError: {remote_err}"

                    # Add helpful retry guidance based on error type
                    error_str = str(remote_err).lower()
                    if "timeout" in error_str or "timed out" in error_str:
                        error_msg += "\n\nRetry suggestions:"
                        error_msg += "\n  - Check your network connection"
                        error_msg += "\n  - The remote server may be slow or overloaded"
                        error_msg += (
                            "\n  - Consider increasing timeout settings if available"
                        )
                    elif "403" in error_str or "forbidden" in error_str:
                        error_msg += "\n\nAuthentication issue detected:"
                        error_msg += (
                            "\n  - Verify you have permission to access this resource"
                        )
                        error_msg += "\n  - Check if authentication credentials are properly configured"
                        error_msg += "\n  - For S3: verify AWS credentials and bucket permissions"
                    elif "404" in error_str or "not found" in error_str:
                        error_msg += "\n\nResource not found:"
                        error_msg += "\n  - Verify the URL is correct"
                        error_msg += "\n  - Check if the file still exists at the remote location"
                        error_msg += (
                            "\n  - Ensure the path doesn't require authentication"
                        )
                    elif "connection" in error_str or "network" in error_str:
                        error_msg += "\n\nNetwork connectivity issue:"
                        error_msg += "\n  - Check your internet connection"
                        error_msg += (
                            "\n  - Verify firewall settings aren't blocking the request"
                        )
                        error_msg += "\n  - Try accessing the URL in a browser to test connectivity"
                    else:
                        error_msg += "\n\nTroubleshooting tips:"
                        error_msg += "\n  - Verify the URL is accessible"
                        error_msg += (
                            "\n  - Check if authentication/credentials are needed"
                        )
                        error_msg += (
                            "\n  - Try downloading the file manually to test access"
                        )

                    raise RemoteSourceError(error_msg) from remote_err
                else:
                    # Re-raise for local files
                    raise
        else:
            raise ConfigError(
                f"Unsupported file type '{file_suffix}' for: {fs.path} (alias: '{fs.alias}')"
            )

        if lf is None:
            raise DataIngestError(
                f"Internal error: LazyFrame is None after initial load for '{fs.alias}'."
            )

        original_schema = lf.collect_schema()

        # --- Column Name Validation ---
        _validate_column_names(list(original_schema.names()), fs.alias)

        # --- Column Selection ---
        if fs.cols != "All":
            if fs.cols == "None":
                return pl.LazyFrame()  # Empty frame
            cols_to_select = fs.cols if isinstance(fs.cols, list) else []
            if not cols_to_select:
                logger.warning(
                    f"No columns specified for selection in alias '{fs.alias}'. Selecting all."
                )
            else:
                valid_cols = [c for c in cols_to_select if c in original_schema]
                if len(valid_cols) < len(cols_to_select):
                    missing = set(cols_to_select) - set(valid_cols)
                    logger.warning(
                        f"Alias '{fs.alias}': Specified columns not found: {missing}. Selecting available: {valid_cols}"
                    )
                if not valid_cols:
                    logger.warning(
                        f"Alias '{fs.alias}': No valid columns found for selection spec: {cols_to_select}. Returning empty frame."
                    )
                    return pl.LazyFrame()
                lf = lf.select(valid_cols)

        # --- Column Renaming ---
        if fs.rename:
            lf = lf.rename(fs.rename)

        # --- JSON Column Normalization ---
        if fs.json_columns_to_normalize:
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

        # --- Row Filtering ---
        if fs.row_query:
            if lf is None:
                raise DataIngestError(
                    "LazyFrame became None unexpectedly before row query."
                )
            lf = lf.filter(pl.sql_expr(fs.row_query))

        # --- Final Checks ---
        if lf is None:
            raise DataIngestError(
                "LazyFrame became None unexpectedly at end of processing."
            )
        final_schema = lf.collect_schema()
        if (
            not final_schema
            and fs.cols != "None"
            and (isinstance(fs.cols, list) and fs.cols)
        ):
            logger.warning(
                f"Alias '{fs.alias}': Resulted in empty schema (cols spec: {fs.cols})."
            )

        logger.debug(f"Alias '{fs.alias}': Loaded successfully. Schema: {final_schema}")
        return lf

    except FileNotFoundError:
        raise
    except ConfigError:
        raise
    except DataIngestError:
        raise
    except pl.PolarsError as e:
        raise DataIngestError(
            f"Polars error processing {fs.path} ('{fs.alias}'): {e}"
        ) from e
    except Exception as e:
        raise DataIngestError(
            f"Unexpected error loading {fs.path} ('{fs.alias}'): {e}"
        ) from e
