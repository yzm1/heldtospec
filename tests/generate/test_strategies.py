import pytest
import polars as pl
from datetime import datetime, date
from quivra.generate.models import ColumnSpec, DataType, DistributionType
from quivra.generate.strategies.numeric import NumericGenerator
from quivra.generate.strategies.string import StringGenerator
from quivra.generate.strategies.temporal import TemporalGenerator
from quivra.generate.strategies.boolean import BooleanGenerator

def test_numeric_strategy_uniform():
    spec = ColumnSpec(
        name="num",
        data_type=DataType.FLOAT,
        min_value=10,
        max_value=20,
        distribution=DistributionType.UNIFORM
    )
    strategy = NumericGenerator(spec)
    # Wrap in Series as strategies return lists/arrays
    series = pl.Series(strategy.generate(100))
    
    assert series.dtype == pl.Float64
    assert series.len() == 100
    assert series.min() >= 10
    assert series.max() <= 20

def test_numeric_strategy_integer():
    spec = ColumnSpec(
        name="int_col",
        data_type=DataType.INTEGER,
        min_value=0,
        max_value=10
    )
    strategy = NumericGenerator(spec)
    series = pl.Series(strategy.generate(50))
    
    assert series.dtype == pl.Int64
    assert series.min() >= 0
    assert series.max() <= 10
    # Check that all values are integers (no decimals)
    assert all(x == int(x) for x in series.to_list())

def test_string_strategy_categorical():
    allowed = ["A", "B", "C"]
    spec = ColumnSpec(
        name="cat",
        data_type=DataType.STRING,
        allowed_values=allowed,
        distribution=DistributionType.CATEGORICAL
    )
    strategy = StringGenerator(spec)
    series = pl.Series(strategy.generate(100))
    
    assert series.dtype == pl.String
    assert set(series.unique().to_list()).issubset(set(allowed))

def test_string_strategy_regex():
    spec = ColumnSpec(
        name="reg",
        data_type=DataType.STRING,
        regex_pattern=r"user_\d{3}"
    )
    strategy = StringGenerator(spec)
    series = pl.Series(strategy.generate(20))
    
    import re
    pattern = re.compile(r"user_\d{3}")
    for val in series:
        assert pattern.match(val)

def test_temporal_strategy_date():
    spec = ColumnSpec(
        name="dt",
        data_type=DataType.DATE,
        min_value="2023-01-01",
        max_value="2023-01-31"
    )
    strategy = TemporalGenerator(spec)
    series = pl.Series(strategy.generate(50))
    
    assert series.dtype == pl.Date
    min_date = date(2023, 1, 1)
    max_date = date(2023, 1, 31)
    assert series.min() >= min_date
    assert series.max() <= max_date

def test_boolean_strategy():
    spec = ColumnSpec(
        name="bool_col",
        data_type=DataType.BOOLEAN
    )
    strategy = BooleanGenerator(spec)
    series = pl.Series(strategy.generate(100))
    
    assert series.dtype == pl.Boolean
    assert series.len() == 100
    # Should likely have both True and False with enough samples
    assert series.n_unique() <= 2
