"""Data generators for testing."""

import random
import string
from datetime import date, timedelta
from typing import Literal

import polars as pl


def generate_numeric_column(
    name: str,
    rows: int,
    min_val: float = 0.0,
    max_val: float = 100.0,
    dtype: Literal["int", "float"] = "float",
    seed: int | None = None,
) -> pl.Series:
    """
    Generate a numeric column with random values.

    Parameters
    ----------
    name : str
        Column name.
    rows : int
        Number of rows.
    min_val : float, default=0.0
        Minimum value.
    max_val : float, default=100.0
        Maximum value.
    dtype : "int" | "float", default="float"
        Data type.
    seed : int | None
        Random seed.

    Returns
    -------
    pl.Series
        Generated column.
    """
    if seed is not None:
        random.seed(seed)

    values: list[int | float]
    if dtype == "int":
        values = [random.randint(int(min_val), int(max_val)) for _ in range(rows)]
    else:
        values = [random.uniform(min_val, max_val) for _ in range(rows)]

    return pl.Series(name, values)


def generate_string_column(
    name: str,
    rows: int,
    categories: list[str] | None = None,
    length: int = 10,
    seed: int | None = None,
) -> pl.Series:
    """
    Generate a string column.

    Parameters
    ----------
    name : str
        Column name.
    rows : int
        Number of rows.
    categories : list[str] | None
        If provided, randomly samples from these categories.
        If None, generates random strings of specified length.
    length : int, default=10
        Length of random strings (ignored if categories provided).
    seed : int | None
        Random seed.

    Returns
    -------
    pl.Series
        Generated column.
    """
    if seed is not None:
        random.seed(seed)

    if categories:
        values = [random.choice(categories) for _ in range(rows)]
    else:
        values = [
            "".join(random.choices(string.ascii_letters, k=length)) for _ in range(rows)
        ]

    return pl.Series(name, values)


def generate_date_column(
    name: str,
    rows: int,
    start_date: date | None = None,
    end_date: date | None = None,
    seed: int | None = None,
) -> pl.Series:
    """
    Generate a date column with random dates.

    Parameters
    ----------
    name : str
        Column name.
    rows : int
        Number of rows.
    start_date : date | None
        Start date. Defaults to 2020-01-01.
    end_date : date | None
        End date. Defaults to 2025-12-31.
    seed : int | None
        Random seed.

    Returns
    -------
    pl.Series
        Generated column.
    """
    if seed is not None:
        random.seed(seed)

    if start_date is None:
        start_date = date(2020, 1, 1)
    if end_date is None:
        end_date = date(2025, 12, 31)

    days_between = (end_date - start_date).days
    values = [
        start_date + timedelta(days=random.randint(0, days_between))
        for _ in range(rows)
    ]

    return pl.Series(name, values)


def generate_categorical_column(
    name: str,
    rows: int,
    categories: list[str],
    distribution: list[float] | None = None,
    seed: int | None = None,
) -> pl.Series:
    """
    Generate a categorical column with specified distribution.

    Parameters
    ----------
    name : str
        Column name.
    rows : int
        Number of rows.
    categories : list[str]
        Category values.
    distribution : list[float] | None
        Probability distribution for categories (must sum to 1.0).
        If None, uses uniform distribution.
    seed : int | None
        Random seed.

    Returns
    -------
    pl.Series
        Generated column.

    Examples
    --------
    >>> col = generate_categorical_column(
    ...     "status",
    ...     rows=100,
    ...     categories=["active", "inactive", "pending"],
    ...     distribution=[0.7, 0.2, 0.1]  # 70% active, 20% inactive, 10% pending
    ... )
    """
    if seed is not None:
        random.seed(seed)

    if distribution is None:
        distribution = [1.0 / len(categories)] * len(categories)

    assert len(distribution) == len(categories), (
        "Distribution must match categories length"
    )
    assert abs(sum(distribution) - 1.0) < 0.001, "Distribution must sum to 1.0"

    values = random.choices(categories, weights=distribution, k=rows)
    return pl.Series(name, values)


def generate_null_column(
    column: pl.Series,
    null_fraction: float = 0.1,
    seed: int | None = None,
) -> pl.Series:
    """
    Inject nulls into a column.

    Parameters
    ----------
    column : pl.Series
        Column to modify.
    null_fraction : float, default=0.1
        Fraction of values to set as null (0.0 to 1.0).
    seed : int | None
        Random seed.

    Returns
    -------
    pl.Series
        Column with nulls injected.
    """
    if seed is not None:
        random.seed(seed)

    if null_fraction <= 0:
        return column

    values = column.to_list()
    rows = len(values)
    null_count = int(rows * null_fraction)

    if null_count > 0:
        null_indices = random.sample(range(rows), null_count)
        for idx in null_indices:
            values[idx] = None

    return pl.Series(column.name, values)


def generate_dataframe_with_nulls(
    df: pl.DataFrame | pl.LazyFrame,
    null_columns: dict[str, float],
    seed: int | None = None,
) -> pl.DataFrame:
    """
    Generate a DataFrame with nulls injected into specified columns.

    Parameters
    ----------
    df : pl.DataFrame | pl.LazyFrame
        Source DataFrame.
    null_columns : dict[str, float]
        Mapping of column names to null fractions (0.0 to 1.0).
    seed : int | None
        Random seed.

    Returns
    -------
    pl.DataFrame
        DataFrame with nulls injected.

    Examples
    --------
    >>> df = pl.DataFrame({"a": [1, 2, 3], "b": [4, 5, 6]})
    >>> df_with_nulls = generate_dataframe_with_nulls(
    ...     df,
    ...     null_columns={"a": 0.3, "b": 0.5}  # 30% nulls in 'a', 50% in 'b'
    ... )
    """
    if hasattr(df, "collect"):
        df = df.collect()

    result_columns = {}
    for col_name in df.columns:
        col = df[col_name]
        if col_name in null_columns:
            col = generate_null_column(col, null_columns[col_name], seed=seed)
        result_columns[col_name] = col

    return pl.DataFrame(result_columns)
