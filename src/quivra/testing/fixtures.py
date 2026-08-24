"""Test fixtures for plugin development."""

import tempfile
from pathlib import Path
from typing import Any

import polars as pl
import pytest
import yaml


def create_sample_dataframe(
    rows: int = 100,
    columns: dict[str, str] | None = None,
    nulls: float = 0.0,
    seed: int = 42,
) -> pl.LazyFrame:
    """
    Create a sample LazyFrame for testing.

    Parameters
    ----------
    rows : int, default=100
        Number of rows to generate.
    columns : dict[str, str] | None
        Column definitions. Keys are column names, values are types:
        - "int": integer column
        - "float": float column
        - "str": string column
        - "bool": boolean column
        - "date": date column
        If None, creates default columns (id, value, category).
    nulls : float, default=0.0
        Fraction of null values to inject (0.0 = no nulls, 1.0 = all nulls).
    seed : int, default=42
        Random seed for reproducibility.

    Returns
    -------
    pl.LazyFrame
        Generated test dataframe.

    Examples
    --------
    >>> df = create_sample_dataframe(rows=50, nulls=0.1)
    >>> df = create_sample_dataframe(
    ...     rows=100,
    ...     columns={"user_id": "int", "score": "float", "name": "str"},
    ... )
    """
    import random
    from datetime import date, timedelta

    random.seed(seed)

    if columns is None:
        columns = {"id": "int", "value": "float", "category": "str"}

    data: dict[str, list[Any]] = {}

    for col_name, col_type in columns.items():
        vals: list[Any]
        if col_type == "int":
            vals = [random.randint(1, 1000) for _ in range(rows)]
        elif col_type == "float":
            vals = [random.uniform(0.0, 100.0) for _ in range(rows)]
        elif col_type == "str":
            categories = ["A", "B", "C", "D", "E"]
            vals = [random.choice(categories) for _ in range(rows)]
        elif col_type == "bool":
            vals = [random.choice([True, False]) for _ in range(rows)]
        elif col_type == "date":
            start_date = date(2020, 1, 1)
            vals = [
                start_date + timedelta(days=random.randint(0, 365)) for _ in range(rows)
            ]
        else:
            raise ValueError(f"Unsupported column type: {col_type}")

        # Inject nulls
        if nulls > 0:
            null_count = int(rows * nulls)
            null_indices = random.sample(range(rows), null_count)
            for idx in null_indices:
                vals[idx] = None

        data[col_name] = vals

    return pl.LazyFrame(data)


def create_temp_csv(
    data: pl.DataFrame | dict[str, list],
    filename: str = "test.csv",
    tmp_dir: Path | None = None,
) -> Path:
    """
    Create a temporary CSV file for testing.

    Parameters
    ----------
    data : pl.DataFrame | dict
        Data to write. Can be a Polars DataFrame or dict of columns.
    filename : str, default="test.csv"
        Name of the CSV file.
    tmp_dir : Path | None
        Directory to write to. If None, uses system temp directory.

    Returns
    -------
    Path
        Path to the created CSV file.

    Examples
    --------
    >>> path = create_temp_csv({"id": [1, 2, 3], "value": [10, 20, 30]})
    >>> df = pl.scan_csv(path)
    """
    if isinstance(data, dict):
        data = pl.DataFrame(data)

    if tmp_dir is None:
        tmp_dir = Path(tempfile.mkdtemp())

    filepath = tmp_dir / filename
    data.write_csv(filepath)
    return filepath


def create_temp_json(
    data: list[dict] | dict,
    filename: str = "test.json",
    tmp_dir: Path | None = None,
) -> Path:
    """
    Create a temporary JSON file for testing.

    Parameters
    ----------
    data : list[dict] | dict
        JSON data to write.
    filename : str, default="test.json"
        Name of the JSON file.
    tmp_dir : Path | None
        Directory to write to. If None, uses system temp directory.

    Returns
    -------
    Path
        Path to the created JSON file.
    """
    import json

    if tmp_dir is None:
        tmp_dir = Path(tempfile.mkdtemp())

    filepath = tmp_dir / filename
    with open(filepath, "w") as f:
        json.dump(data, f)
    return filepath


def create_temp_parquet(
    data: pl.DataFrame | dict[str, list],
    filename: str = "test.parquet",
    tmp_dir: Path | None = None,
) -> Path:
    """
    Create a temporary Parquet file for testing.

    Parameters
    ----------
    data : pl.DataFrame | dict
        Data to write. Can be a Polars DataFrame or dict of columns.
    filename : str, default="test.parquet"
        Name of the Parquet file.
    tmp_dir : Path | None
        Directory to write to. If None, uses system temp directory.

    Returns
    -------
    Path
        Path to the created Parquet file.
    """
    if isinstance(data, dict):
        data = pl.DataFrame(data)

    if tmp_dir is None:
        tmp_dir = Path(tempfile.mkdtemp())

    filepath = tmp_dir / filename
    data.write_parquet(filepath)
    return filepath


def create_temp_config(
    sources: dict[str, dict],
    tasks: list[dict] | None = None,
    checks: list[dict] | None = None,
    outputs: list[dict] | None = None,
    filename: str = "test_config.yaml",
    tmp_dir: Path | None = None,
) -> Path:
    """
    Create a temporary Quivra configuration file for testing.

    Parameters
    ----------
    sources : dict[str, dict]
        Data sources configuration.
    tasks : list[dict] | None
        Validation tasks configuration.
    checks : list[dict] | None
        Quality gates configuration.
    outputs : list[dict] | None
        Output targets configuration.
    filename : str, default="test_config.yaml"
        Name of the config file.
    tmp_dir : Path | None
        Directory to write to. If None, uses system temp directory.

    Returns
    -------
    Path
        Path to the created configuration file.

    Examples
    --------
    >>> config_path = create_temp_config(
    ...     sources={"data": {"type": "csv", "path": "data.csv"}},
    ...     tasks=[{
    ...         "name": "validate",
    ...         "source": "data",
    ...         "metrics": [{"metric": "row_count"}]
    ...     }]
    ... )
    """
    if tmp_dir is None:
        tmp_dir = Path(tempfile.mkdtemp())

    config: dict[str, Any] = {"sources": sources}
    if tasks:
        config["tasks"] = tasks
    if checks:
        config["checks"] = checks
    if outputs:
        config["outputs"] = outputs

    filepath = tmp_dir / filename
    with open(filepath, "w") as f:
        yaml.dump(config, f)
    return filepath


@pytest.fixture
def temp_workspace(tmp_path: Path) -> Path:
    """
    Pytest fixture providing a temporary workspace directory.

    Yields
    ------
    Path
        Temporary directory for test files.

    Examples
    --------
    >>> def test_my_plugin(temp_workspace):
    ...     csv_file = temp_workspace / "data.csv"
    ...     # write test data...
    """
    return tmp_path
