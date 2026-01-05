from typing import Any

import fsspec
import polars as pl
import yaml

from ..errors import DataIngestError


def read_yaml(path: str) -> pl.DataFrame:
    """
    Reads a YAML file into a Polars DataFrame (eagerly).
    Supports local and remote paths via fsspec.
    """
    try:
        with fsspec.open(path, "r") as f:
            data = yaml.safe_load(f)

        if data is None:
            return pl.DataFrame([])

        if isinstance(data, list):
            return pl.DataFrame(data)
        elif isinstance(data, dict):
            return pl.DataFrame([data])
        else:
            # Scalar or other type
            return pl.DataFrame([{"value": data}])

    except Exception as e:
        raise DataIngestError(f"Error reading YAML file '{path}': {e}") from e
