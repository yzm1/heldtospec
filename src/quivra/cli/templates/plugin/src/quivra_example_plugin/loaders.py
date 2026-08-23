"""Example custom loaders for Quivra.

This module demonstrates how to create custom file loaders that can be
registered via the quivra.loaders entry point.

Loader functions must:
- Accept a file path string as the single argument
- Return a polars.LazyFrame
"""

from pathlib import Path

import polars as pl


def read_xyz(path: str) -> pl.LazyFrame:
    """
    Example loader for a hypothetical .xyz format.

    This demonstrates a custom file loader that reads a simple format:
    - Line 1: Header with comma-separated column names
    - Remaining lines: Comma-separated values

    The format is essentially CSV but with a different extension,
    showing how to add support for custom file types.

    Args:
        path: Path to the .xyz file

    Returns:
        A polars LazyFrame containing the parsed data

    Usage:
        Register in pyproject.toml:
            [project.entry-points."quivra.loaders"]
            ".xyz" = "quivra_example_plugin.loaders:read_xyz"

        Then in your config (note `sources` is a LIST, and each source
        names its files - a mapping is rejected by RootConfig):
            sources:
              - name: my_data
                files:
                  - alias: main
                    path: data/measurements.xyz
    """
    # This example just wraps CSV parsing, but you could implement
    # any custom parsing logic here
    return pl.scan_csv(path)


def read_keyvalue(path: str) -> pl.LazyFrame:
    """
    Example loader for a key=value format.

    Demonstrates a truly custom parser for a simple format:
        key1=value1
        key2=value2
        ...

    Converts to a DataFrame with 'key' and 'value' columns.

    Args:
        path: Path to the key-value file

    Returns:
        A polars LazyFrame with 'key' and 'value' columns
    """
    keys: list[str] = []
    values: list[str] = []

    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                key, value = line.split("=", 1)
                keys.append(key.strip())
                values.append(value.strip())

    # Create a DataFrame and convert to LazyFrame
    df = pl.DataFrame({"key": keys, "value": values})
    return df.lazy()
