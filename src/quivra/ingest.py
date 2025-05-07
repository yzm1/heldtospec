# --- src/quivra/ingest.py ---

import functools
import json
import pathlib
from typing import Dict, List, Optional, cast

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
        return pl.DataFrame(data if isinstance(data, list) else list(data.values()))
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
    struct_df = df.select(pl.struct(pl.all()).alias("root"))
    current_expr: pl.Expr = pl.col("root")

    path_parts = data_path.split(".")
    try:
        for part in path_parts:
            current_expr = current_expr.struct.field(part)

        final_col_name = path_parts[-1]
        df_result = struct_df.select(current_expr.alias(final_col_name))

        result_schema = df_result.collect_schema()
        if final_col_name not in result_schema:
            logger.warning(
                f"Data path '{data_path}' resulted in missing column '{final_col_name}'. Returning empty frame."
            )
            return pl.DataFrame()

        final_col_type = result_schema[final_col_name]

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
                        # FIXED: Removed prefix argument from unnest
                        df_result = df_result.unnest(final_col_name)
                    else:
                        df_result = df_result.drop(final_col_name)
                elif final_col_name not in exploded_schema:
                    logger.warning(
                        f"Column '{final_col_name}' disappeared after explode (all null lists?)."
                    )
        return df_result
    except Exception as e:
        raise DataIngestError(
            f"Failed to apply data_path '{data_path}'. Error: {e}"
        ) from e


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

        # --- Check if lf is None before proceeding ---
        if lf is None:
            raise DataIngestError(
                f"Internal error: LazyFrame is None after initial load for '{fs.alias}'."
            )

        if fs.cols != "All":
            if fs.cols == "None":
                return pl.LazyFrame()
            lf = lf.select(fs.cols)
        if fs.rename:
            lf = lf.rename(fs.rename)

        if fs.json_columns_to_normalize:
            logger.debug(
                f"Alias '{fs.alias}': Normalizing JSON columns: {fs.json_columns_to_normalize}"
            )
            current_schema = lf.collect_schema()
            cols_to_drop_final = []

            for col_to_norm in fs.json_columns_to_normalize:
                if col_to_norm in current_schema:
                    logger.debug(f"  Normalizing JSON in column '{col_to_norm}'")
                    struct_col = f"_{col_to_norm}_struct"

                    # FIXED: Ensure lf is not None before calling with_columns
                    if lf is None:
                        raise DataIngestError(
                            "LazyFrame became None unexpectedly before JSON normalization."
                        )  # Should not happen
                    lf = lf.with_columns(
                        pl.coalesce(
                            pl.col(col_to_norm)
                            .cast(pl.String)
                            .str.json_decode(dtype=pl.Struct([])),
                            pl.lit(None, dtype=pl.Struct([])),
                        ).alias(struct_col)
                    )
                    cols_to_drop_final.append(col_to_norm)

                    temp_schema = lf.collect_schema()
                    if struct_col in temp_schema and isinstance(
                        temp_schema[struct_col], pl.Struct
                    ):
                        struct_type = cast(pl.Struct, temp_schema[struct_col])
                        # FIXED: Access fields attribute safely
                        if struct_type.fields:
                            # FIXED: Removed prefix argument
                            lf = lf.unnest(
                                struct_col
                            )  # Polars auto-prefixes based on struct_col name
                        else:
                            logger.debug(
                                f"Struct column '{struct_col}' has no fields, skipping unnest."
                            )
                        cols_to_drop_final.append(struct_col)
                    else:
                        logger.warning(
                            f"Column '{struct_col}' not a Struct or doesn't exist after creation. Dropping."
                        )
                        if struct_col in temp_schema:
                            cols_to_drop_final.append(struct_col)
                else:
                    logger.warning(
                        f"  Column '{col_to_norm}' for JSON normalization not found in cols: {list(current_schema.keys())}"
                    )

            # FIXED: Ensure lf is not None before calling drop
            if lf is None:
                raise DataIngestError(
                    "LazyFrame became None unexpectedly before dropping columns."
                )
            final_schema_before_drop = lf.collect_schema()  # FIXED: Check lf not None
            cols_to_drop_existing = [
                c for c in cols_to_drop_final if c in final_schema_before_drop
            ]
            if cols_to_drop_existing:
                lf = lf.drop(cols_to_drop_existing)  # FIXED: Check lf not None

        if fs.row_query:
            # FIXED: Ensure lf is not None before calling filter
            if lf is None:
                raise DataIngestError(
                    "LazyFrame became None unexpectedly before row query."
                )
            lf = lf.filter(pl.sql_expr(fs.row_query))

        # --- Final Checks ---
        # FIXED: Ensure lf is not None before calling collect_schema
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
        # FIXED: Ensure lf is not None before returning
        if lf is None:
            raise DataIngestError("Final LazyFrame is None before return.")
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
