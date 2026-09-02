import polars as pl
import yaml

from ..errors import DataIngestError
from ..resources import ManagedFsspecFile


def read_yaml(path: str, columns: tuple[str, ...] | None = None) -> pl.DataFrame:
    """
    Reads a YAML file into a Polars DataFrame (eagerly).
    Supports local and remote paths via fsspec.
    """
    try:
        with ManagedFsspecFile(path, "r") as f:
            data = yaml.safe_load(f)

        if data is None:
            # Raise rather than return an empty frame. An empty file is a
            # data problem, and an empty frame reported it as a config one: the
            # frame has no columns, so it flowed on and failed later as
            # "Task 't' column filters resolve to no columns" - exit 1,
            # CONFIG_ERROR, blaming the user's config for an empty data file.
            # csv, parquet, json and xml all exit 2 on the same input, and the
            # two codes send different people to investigate.
            raise DataIngestError(
                f"YAML file '{path}' is empty or contains no documents."
            )

        df = None
        if isinstance(data, list):
            df = pl.DataFrame(data)
        elif isinstance(data, dict):
            df = pl.DataFrame([data])
        else:
            # Scalar or other type
            df = pl.DataFrame([{"value": data}])

        cols_list = list(columns) if columns else None
        if cols_list:
            # Check if columns exist? Polars selection might fail if missing.
            # safe selection?
            if set(cols_list).issubset(df.columns):
                return df.select(cols_list)
            # If not all present, return full and let core logic handle missing?
            # Core logic calls select again, so returning full is safe.
            # But optimization wise, we want to prune.
            # If missing, we can't prune fully.
            # Let's return full if mismatch and let upstream handle validation.
            pass

        return df

    except Exception as e:
        raise DataIngestError(f"Error reading YAML file '{path}': {e}") from e
