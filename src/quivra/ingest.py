# --- src/quivra/ingest.py ---

import functools
import json
import pathlib
from typing import Any, Dict, List, Optional, cast  # Added Any

import polars as pl

from .config import FileSpec
from .errors import ConfigError, DataIngestError
from .log import logger


@functools.cache
def _read_csv(path_str: str) -> pl.LazyFrame:
    """Reads a CSV file lazily using Polars scan_csv."""
    logger.debug(f"Reading CSV: {path_str}")
    return pl.scan_csv(path_str, infer_schema_length=1000)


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
            return pl.DataFrame({"value": data})
        return pl.DataFrame(data)
    except json.JSONDecodeError as e:
        raise DataIngestError(f"Failed to decode JSON from {p}: {e}") from e
    except Exception as e:
        raise DataIngestError(f"Error processing JSON file {p}: {e}") from e


_LOADERS = {".csv": _read_csv}


def _apply_data_path(df: pl.DataFrame, data_path: str) -> pl.DataFrame:
    """Navigates nested data structure in an eager DataFrame based on a dot-path."""
    logger.debug(
        f"Applying data_path: '{data_path}' to DataFrame with schema: {df.schema}"
    )
    current_expr: pl.Expr = pl.struct(pl.all())

    path_parts = data_path.split(".")
    try:
        for part in path_parts:
            current_expr = current_expr.struct.field(part)

        final_col_name = path_parts[-1]
        df_result = df.select(current_expr.alias(final_col_name))

        result_schema = df_result.collect_schema()
        if final_col_name not in result_schema:
            logger.warning(
                f"Data path '{data_path}' resulted in missing column '{final_col_name}'. Returning empty frame."
            )
            return pl.DataFrame(schema={final_col_name: pl.Unknown})

        final_col_type = result_schema[final_col_name]

        # If the result is a list of structs, explode and unnest
        if isinstance(final_col_type, pl.List):
            inner_type = final_col_type.inner
            if isinstance(inner_type, pl.Struct):
                logger.debug(
                    f"Exploding list of structs in column '{final_col_name}' from data_path."
                )
                df_result = df_result.explode(final_col_name)
                exploded_schema = df_result.collect_schema()
                if final_col_name in exploded_schema and isinstance(
                    exploded_schema[final_col_name], pl.Struct
                ):
                    struct_type = cast(pl.Struct, exploded_schema[final_col_name])
                    if struct_type.fields:
                        df_result = df_result.unnest(final_col_name)
                    else:
                        df_result = df_result.drop(final_col_name)
                elif final_col_name not in exploded_schema:
                    logger.warning(
                        f"Column '{final_col_name}' disappeared after explode (all null lists?)."
                    )
        # If the result is a single struct column, unnest it
        elif isinstance(final_col_type, pl.Struct):
            logger.debug(f"Column '{final_col_name}' is a struct. Unnesting.")
            if final_col_type.fields:
                df_result = df_result.unnest(final_col_name)
            else:
                df_result = df_result.drop(final_col_name)

        return df_result
    except Exception as e:
        raise DataIngestError(
            f"Failed to apply data_path '{data_path}'. Error: {e}"
        ) from e


def _safe_json_loads(json_string: Optional[str]) -> Optional[Dict[str, Any]]:
    """Safely parse a JSON string, returning None on error."""
    if json_string is None:
        return None
    try:
        return json.loads(json_string)
    except (json.JSONDecodeError, TypeError):
        return None


def load_file(fs: FileSpec) -> pl.LazyFrame:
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
    lf: Optional[pl.LazyFrame] = None

    try:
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

        # --- Selection, Rename, Filter ---
        if fs.cols != "All":
            if fs.cols == "None":
                return pl.LazyFrame()
            cols_to_select = fs.cols if isinstance(fs.cols, list) else []
            if not cols_to_select:
                logger.warning(
                    f"No columns specified for selection in alias '{fs.alias}' with cols spec: {fs.cols}. Selecting all."
                )
            else:
                current_cols = lf.collect_schema().names()
                valid_cols = [c for c in cols_to_select if c in current_cols]
                if len(valid_cols) < len(cols_to_select):
                    missing = set(cols_to_select) - set(valid_cols)
                    logger.warning(
                        f"Alias '{fs.alias}': Specified columns not found: {missing}. Selecting available: {valid_cols}"
                    )
                lf = lf.select(valid_cols)

        if fs.rename:
            lf = lf.rename(fs.rename)

        # --- JSON Normalization (Robust Fallback) ---
        if fs.json_columns_to_normalize:
            logger.debug(
                f"Alias '{fs.alias}': Normalizing JSON columns using robust method: {fs.json_columns_to_normalize}"
            )
            if lf is None:
                raise DataIngestError(
                    "LazyFrame became None before JSON normalization."
                )

            current_schema = lf.collect_schema()
            cols_to_drop = []

            # Collect necessary columns eagerly for map_elements
            # Selecting only the columns needed for normalization + others to keep
            cols_to_keep = [
                c
                for c in current_schema.names()
                if c not in fs.json_columns_to_normalize
            ]
            cols_for_norm = [
                c for c in fs.json_columns_to_normalize if c in current_schema
            ]

            if not cols_for_norm:
                logger.warning(
                    f"Alias '{fs.alias}': No specified JSON normalization columns found."
                )
            else:
                try:
                    # Collect only the required columns
                    df_collected = lf.select(cols_for_norm + cols_to_keep).collect()

                    parsed_structs = {}
                    for col_name in cols_for_norm:
                        logger.debug(
                            f"  Parsing JSON strings in column '{col_name}' using map_elements."
                        )
                        # Apply safe json.loads row by row
                        parsed_dicts_series = df_collected.get_column(
                            col_name
                        ).map_elements(_safe_json_loads, return_dtype=pl.Object)
                        # Attempt to convert series of dicts/None back to struct
                        try:
                            # Create a DataFrame from the series of dicts
                            struct_df = pl.DataFrame({col_name: parsed_dicts_series})
                            # Unnest the column containing dicts
                            unnested_df = struct_df.unnest(col_name)
                            # Add unnested columns to our result cache
                            for new_col in unnested_df.columns:
                                parsed_structs[new_col] = unnested_df.get_column(
                                    new_col
                                )
                            cols_to_drop.append(col_name)  # Mark original for dropping
                            logger.debug(
                                f"  Successfully parsed and unnested '{col_name}' -> {unnested_df.columns}"
                            )

                        except Exception as struct_err:
                            logger.warning(
                                f"  Could not convert parsed JSON in '{col_name}' to Struct column: {struct_err}. Keeping original column."
                            )

                    # Combine original non-normalized columns with new normalized ones
                    final_df_cols = {
                        col: df_collected.get_column(col) for col in cols_to_keep
                    }
                    final_df_cols.update(parsed_structs)  # Add the new columns

                    # Create new DataFrame, convert back to LazyFrame
                    lf = pl.DataFrame(final_df_cols).lazy()

                except Exception as map_err:
                    logger.error(
                        f"Error during robust JSON normalization for alias '{fs.alias}': {map_err}",
                        exc_info=True,
                    )
                    # Keep original frame if robust normalization fails
                    lf = lf  # No change

        # --- Row Query Filter ---
        if fs.row_query:
            if lf is None:
                raise DataIngestError(
                    "LazyFrame became None unexpectedly before row query."
                )
            lf = lf.filter(pl.sql_expr(fs.row_query))

        if lf is None:
            raise DataIngestError(
                "LazyFrame became None unexpectedly at end of processing."
            )

        final_schema = lf.collect_schema()
        if (
            not final_schema
            and fs.cols != "None"
            and (isinstance(fs.cols, list) and fs.cols != [])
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
