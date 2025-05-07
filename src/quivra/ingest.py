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
                # After explode, final_col_name should be a struct, try to unnest it
                exploded_schema = df_result.collect_schema()
                if final_col_name in exploded_schema and isinstance(
                    exploded_schema[final_col_name], pl.Struct
                ):
                    struct_type = cast(pl.Struct, exploded_schema[final_col_name])
                    if struct_type.fields:
                        df_result = df_result.unnest(final_col_name)
                    else:  # Struct with no fields, drop it
                        df_result = df_result.drop(final_col_name)
                elif final_col_name not in exploded_schema:
                    logger.warning(
                        f"Column '{final_col_name}' disappeared after explode (all null lists?)."
                    )
        # If the result is a single struct column, unnest it
        elif isinstance(final_col_type, pl.Struct):
            logger.debug(f"Column '{final_col_name}' is a struct. Unnesting.")
            if final_col_type.fields:  # Check if struct has fields
                df_result = df_result.unnest(final_col_name)
            else:  # Struct with no fields, drop it
                df_result = df_result.drop(final_col_name)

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

        if lf is None:  # Should not happen if logic above is correct
            raise DataIngestError(
                f"Internal error: LazyFrame is None after initial load for '{fs.alias}'."
            )

        if fs.cols != "All":
            if fs.cols == "None":  # Return empty LF with no schema
                return pl.LazyFrame()
            # Ensure fs.cols is a list of strings for selection
            cols_to_select = fs.cols if isinstance(fs.cols, list) else []
            if not cols_to_select:  # if fs.cols was not a list or was an empty list
                logger.warning(
                    f"No columns specified for selection in alias '{fs.alias}' with cols spec: {fs.cols}. Selecting all."
                )
                # To select all, we just don't do a select here, or select pl.all()
            else:
                lf = lf.select(cols_to_select)

        if fs.rename:
            lf = lf.rename(fs.rename)

        if fs.json_columns_to_normalize:
            logger.debug(
                f"Alias '{fs.alias}': Normalizing JSON columns: {fs.json_columns_to_normalize}"
            )
            if lf is None:
                raise DataIngestError(
                    "LazyFrame became None unexpectedly before JSON normalization."
                )

            current_schema = lf.collect_schema()
            cols_to_drop_final = []

            for col_to_norm in fs.json_columns_to_normalize:
                if col_to_norm in current_schema:
                    logger.debug(f"  Normalizing JSON in column '{col_to_norm}'")
                    # Use a temporary unique name for the struct column to avoid conflicts
                    struct_col_temp_suffix = f"_struct_temp_{col_to_norm}"

                    # Attempt JSON decode and handle potential errors
                    try:
                        lf = lf.with_columns(
                            pl.col(col_to_norm)
                            .cast(
                                pl.String, strict=False
                            )  # Allow cast errors to become null
                            .str.json_decode()  # Allow polars to infer dtype
                            .alias(struct_col_temp_suffix)
                        )
                        # Check the schema *after* adding the column to see if it worked
                        temp_schema_after_decode = lf.collect_schema()

                        if (
                            struct_col_temp_suffix in temp_schema_after_decode
                            and isinstance(
                                temp_schema_after_decode[struct_col_temp_suffix],
                                pl.Struct,
                            )
                        ):
                            # Check if the struct actually has fields before unnesting
                            struct_type = cast(
                                pl.Struct,
                                temp_schema_after_decode[struct_col_temp_suffix],
                            )
                            if struct_type.fields:
                                logger.debug(
                                    f"  Successfully decoded '{col_to_norm}' to Struct. Unnesting '{struct_col_temp_suffix}'."
                                )
                                lf = lf.unnest(struct_col_temp_suffix)
                                # Mark original column for dropping only if unnesting happened
                                cols_to_drop_final.append(col_to_norm)
                            else:  # No fields in struct, drop the temporary column
                                lf = lf.drop(struct_col_temp_suffix)
                                logger.debug(
                                    f"  Struct column '{struct_col_temp_suffix}' had no fields after json_decode. Dropped temp column."
                                )
                        else:
                            # json_decode did not result in a struct (might be null, scalar, list)
                            logger.warning(
                                f"  Column '{struct_col_temp_suffix}' was not a Struct after json_decode for '{col_to_norm}'. Type was: {temp_schema_after_decode.get(struct_col_temp_suffix)}. Dropping temp column and keeping original."
                            )
                            if struct_col_temp_suffix in temp_schema_after_decode:
                                lf = lf.drop(struct_col_temp_suffix)

                    except Exception as decode_err:
                        logger.error(
                            f"  Error during json_decode or unnest for column '{col_to_norm}': {decode_err}. Keeping original column.",
                            exc_info=True,
                        )
                        # Ensure temp column doesn't exist if decode failed partway
                        current_cols_after_error = lf.collect_schema().names()
                        if struct_col_temp_suffix in current_cols_after_error:
                            lf = lf.drop(struct_col_temp_suffix)

                else:
                    logger.warning(
                        f"  Column '{col_to_norm}' for JSON normalization not found in cols: {list(current_schema.keys())}"
                    )

            if lf is None:
                raise DataIngestError(
                    "LazyFrame became None unexpectedly before dropping columns for JSON normalization."
                )

            # Drop original JSON string columns that were successfully normalized and unnested
            final_schema_before_drop = lf.collect_schema()
            cols_to_drop_existing = [
                c for c in cols_to_drop_final if c in final_schema_before_drop
            ]
            if cols_to_drop_existing:
                logger.debug(
                    f"  Dropping original JSON columns: {cols_to_drop_existing}"
                )
                lf = lf.drop(cols_to_drop_existing)

        if fs.row_query:
            if lf is None:  # Should not happen
                raise DataIngestError(
                    "LazyFrame became None unexpectedly before row query."
                )
            lf = lf.filter(pl.sql_expr(fs.row_query))

        if lf is None:  # Final check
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
