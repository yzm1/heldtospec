"""Test fixtures for plugin development."""

import tempfile
from pathlib import Path
from typing import Any

import polars as pl
import pytest
import yaml


_DECLARED_DTYPES: dict[str, "pl.DataType"] = {
    "int": pl.Int64(),
    "float": pl.Float64(),
    "str": pl.String(),
    "bool": pl.Boolean(),
    "date": pl.Date(),
}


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

    if rows < 0:
        raise ValueError(f"rows must be non-negative, got {rows}")
    if not 0.0 <= nulls <= 1.0:
        raise ValueError(f"nulls must be between 0.0 and 1.0, got {nulls}")

    rng = random.Random(seed)

    if columns is None:
        columns = {"id": "int", "value": "float", "category": "str"}

    data: dict[str, list[Any]] = {}
    # The declared types are carried through as a schema rather than left to
    # inference. A column the caller asked for as "int" came back as `Null`
    # once every one of its values was nulled -- so `nulls=1.0` silently
    # changed the schema of the frame, and a plugin test written against it
    # was asserting on a type the fixture was never asked for.
    schema: dict[str, pl.DataType] = {}

    for col_name, col_type in columns.items():
        vals: list[Any]
        if col_type == "int":
            vals = [rng.randint(1, 1000) for _ in range(rows)]
        elif col_type == "float":
            vals = [rng.uniform(0.0, 100.0) for _ in range(rows)]
        elif col_type == "str":
            categories = ["A", "B", "C", "D", "E"]
            vals = [rng.choice(categories) for _ in range(rows)]
        elif col_type == "bool":
            vals = [rng.choice([True, False]) for _ in range(rows)]
        elif col_type == "date":
            start_date = date(2020, 1, 1)
            vals = [
                start_date + timedelta(days=rng.randint(0, 365)) for _ in range(rows)
            ]
        else:
            raise ValueError(f"Unsupported column type: {col_type}")

        # Inject nulls
        if nulls > 0:
            null_count = int(rows * nulls)
            null_indices = rng.sample(range(rows), null_count)
            for idx in null_indices:
                vals[idx] = None

        data[col_name] = vals
        schema[col_name] = _DECLARED_DTYPES[col_type]

    return pl.LazyFrame(data, schema=schema)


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
    Create a temporary HeldToSpec configuration file for testing.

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

    from heldtospec.config import RootConfig

    def normalize_source(name: str, raw: dict[str, Any]) -> dict[str, Any]:
        source = dict(raw)
        if "files" in source:
            source.setdefault("name", name)
            return source

        # The old helper documented `type: csv`; HeldToSpec infers file type from
        # the extension and FileSource has never accepted a `type` field.
        source.pop("type", None)
        source.setdefault("alias", name)
        return {"name": name, "files": [source]}

    def normalize_metric(raw: Any) -> Any:
        if not isinstance(raw, dict) or "metric" not in raw:
            return raw
        metric = raw["metric"]
        parameters = {k: v for k, v in raw.items() if k != "metric"}
        return {"name": metric, "parameters": parameters} if parameters else metric

    def normalize_task(raw: dict[str, Any]) -> dict[str, Any]:
        task = dict(raw)
        if "source" in task and "dataset" not in task:
            task["dataset"] = task.pop("source")
        if "metrics" in task and "checks" not in task:
            task["checks"] = [normalize_metric(m) for m in task.pop("metrics")]
        task.setdefault("scope", "table")
        return task

    # `checks` was an undocumented second task list in this helper's legacy
    # signature. Treat it as such rather than writing an unknown root key.
    task_specs = [*(tasks or []), *(checks or [])]
    config = RootConfig.model_validate(
        {
            "data_sources": [
                normalize_source(name, source) for name, source in sources.items()
            ],
            "analysis_tasks": [normalize_task(task) for task in task_specs],
            "outputs": outputs or [],
        }
    ).model_dump(by_alias=True, exclude_none=True, mode="json")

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
