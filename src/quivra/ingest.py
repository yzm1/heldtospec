# src/quivra/ingest.py

import functools
import json
import pathlib
from typing import Any, Dict, List, Optional, Set, cast

import polars as pl

from .config import FileSource
from .errors import ConfigError, DataIngestError
from .log import logger


@functools.cache
def _read_csv(path_str: str) -> pl.LazyFrame:
    """Reads a CSV file lazily using Polars scan_csv."""
    logger.debug(f"Reading CSV: {path_str}")
    # Increase infer_schema_length for better type detection if needed
    # ignore_errors=True can hide issues, consider removing or making configurable
    return pl.scan_csv(path_str, infer_schema_length=1000, ignore_errors=False)


@functools.cache
def _read_json_base(path_str: str) -> pl.DataFrame:
    """Reads and parses the base JSON file eagerly."""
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


_LOADERS = {".csv": _read_csv}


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


def load_file(fs: FileSource) -> pl.LazyFrame:
    """Loads, processes (select, rename, filter, normalize), and returns a LazyFrame."""
    logger.info(f"Loading file (alias: '{fs.alias}') from path: '{fs.path}'")
    file_path = pathlib.Path(fs.path)

    if not file_path.exists():
        raise FileNotFoundError(f"File not found: {file_path} (alias: '{fs.alias}')")
    if not file_path.is_file():
        raise FileNotFoundError(
            f"Path is not a file: {file_path} (alias: '{fs.alias}')"
        )

    file_suffix = file_path.suffix.lower()
    lf: pl.LazyFrame | None = None

    try:
        # --- Initial Load ---
        if file_suffix == ".json":
            df_eager = _read_json_base(str(file_path))
            if fs.data_path:
                df_eager = _apply_data_path(df_eager, fs.data_path)
            lf = df_eager.lazy()
        elif file_suffix in _LOADERS:
            lf = _LOADERS[file_suffix](str(file_path))
        else:
            raise ConfigError(
                f"Unsupported file type '{file_suffix}' for: {file_path} (alias: '{fs.alias}')"
            )

        if lf is None:
            raise DataIngestError(
                f"Internal error: LazyFrame is None after initial load for '{fs.alias}'."
            )

        original_schema = lf.collect_schema()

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
