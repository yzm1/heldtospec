import contextlib
from pathlib import Path

import polars as pl
import questionary  # type: ignore

from ...config import RootConfig
from ...log import logger


# --- File Inspection ---
def inspect_file_schema(
    file_path_str: str, file_type_hint: str | None = None
) -> list[str]:
    """Tries to read the first few rows of a file to get its schema/headers."""
    path = Path(file_path_str)
    if not path.is_file():
        # Use questionary's print method for styled output
        print_result = questionary.print(
            f"Error: File not found at '{file_path_str}'", style="fg:red"
        )
        if print_result is not None:
            try:
                print_result.ask()
            except Exception:
                pass
        return []

    n_rows_inspect = 10
    df: pl.DataFrame | None = None
    try:
        suffix = path.suffix.lower()
        if file_type_hint == "csv" or (not file_type_hint and suffix == ".csv"):
            df = pl.scan_csv(path, n_rows=n_rows_inspect).collect()
        elif (
            file_type_hint == "parquet"
            or (not file_type_hint and suffix == ".parquet")
            or suffix == ".pq"
        ):
            df = pl.scan_parquet(path, n_rows=n_rows_inspect).collect()
        elif (
            file_type_hint == "jsonl"
            or (not file_type_hint and suffix == ".jsonl")
            or suffix == ".ndjson"
        ):
            df = pl.scan_ndjson(path, n_rows=n_rows_inspect).collect()
        elif (
            file_type_hint == "arrow"
            or (not file_type_hint and suffix == ".arrow")
            or suffix == ".ipc"
        ):
            df = pl.scan_ipc(path, n_rows=n_rows_inspect).collect()
        else:
            # Try CSV fallback
            with contextlib.suppress(Exception):
                df = pl.scan_csv(path, n_rows=n_rows_inspect).collect()

        if df is not None:
            return df.columns
    except Exception as e:
        questionary.print(f"Warning: Could not infer schema: {e}", style="fg:yellow")
        return []

    return []


def _get_available_columns_for_estimator(
    config: RootConfig, dataset_name: str
) -> list[str]:
    """Heuristically determines available columns for an estimator's dataset."""
    dataset_def = next(
        (ds for ds in config.data_sources if ds.name == dataset_name), None
    )
    if not dataset_def:
        return []
    all_cols = set()
    for fs in dataset_def.files:
        try:
            initial_cols = inspect_file_schema(fs.path)
            if not initial_cols:
                continue
            current_cols = set()
            if fs.cols == "All":
                current_cols.update(initial_cols)
            elif isinstance(fs.cols, list):
                current_cols.update(c for c in fs.cols if c in initial_cols)
            
            rename_map = fs.rename if fs.rename else {}
            renamed_cols = {rename_map.get(c, c) for c in current_cols}
            all_cols.update(renamed_cols)
            
            if fs.json_columns_to_normalize:
                for norm_col in fs.json_columns_to_normalize:
                    if norm_col in renamed_cols:
                        all_cols.add(f"{norm_col}_<field1>")
                        all_cols.add(f"{norm_col}_<field2>")
        except Exception as e:
            logger.debug(
                f"Ignoring error during heuristic column gathering for {fs.alias}: {e}"
            )
            pass
            
    return sorted(list(all_cols))
