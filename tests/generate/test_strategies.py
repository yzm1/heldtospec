from datetime import date, datetime

import polars as pl
import pytest

from quivra.generate.models import ColumnSpec, DataType, DistributionType
from quivra.generate.strategies.boolean import BooleanGenerator
from quivra.generate.strategies.numeric import NumericGenerator
from quivra.generate.strategies.string import StringGenerator
from quivra.generate.strategies.temporal import TemporalGenerator


def test_numeric_strategy_uniform():
    spec = ColumnSpec(
        name="num",
        data_type=DataType.FLOAT,
        min_value=10,
        max_value=20,
        distribution=DistributionType.UNIFORM,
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
        name="int_col", data_type=DataType.INTEGER, min_value=0, max_value=10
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
        distribution=DistributionType.CATEGORICAL,
    )
    strategy = StringGenerator(spec)
    series = pl.Series(strategy.generate(100))

    assert series.dtype == pl.String
    assert set(series.unique().to_list()).issubset(set(allowed))


def test_string_strategy_regex():
    spec = ColumnSpec(
        name="reg", data_type=DataType.STRING, regex_pattern=r"user_\d{3}"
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
        max_value="2023-01-31",
    )
    strategy = TemporalGenerator(spec)
    series = pl.Series(strategy.generate(50))

    assert series.dtype == pl.Date
    min_date = date(2023, 1, 1)
    max_date = date(2023, 1, 31)
    assert series.min() >= min_date
    assert series.max() <= max_date


def test_boolean_strategy():
    spec = ColumnSpec(name="bool_col", data_type=DataType.BOOLEAN)
    strategy = BooleanGenerator(spec)
    series = pl.Series(strategy.generate(100))

    assert series.dtype == pl.Boolean
    assert series.len() == 100
    # Should likely have both True and False with enough samples
    assert series.n_unique() <= 2


# --- Added by the generate/strategies/ audit --------------------------------
#
# `--seed` promises the same data from the same inputs, and one column type
# quietly opted out: exrex draws from the *global* random module, not from the
# seeded generator, so a regex column ignored the seed entirely:
#
#     regex column, same seed twice:
#       ['VWD', 'QIL', 'RBX', 'LEQ'] ['HZZ', 'ENC', 'HYC', 'FKK']
#     reproducible: False
#
# And a numeric column carrying allowed_values fell through to the uniform
# fallback, generating values outside the set it declared - while the string
# strategy honoured the same field all along.


def _values(seed=42, rows=5, **kw):
    from quivra.generate.generators import DataGenerator
    from quivra.generate.models import ColumnSpec, GenerationPlan, TableSpec

    spec = TableSpec(
        name="t", row_count=rows, seed=seed, columns=[ColumnSpec(name="v", **kw)]
    )
    return DataGenerator(GenerationPlan(tables=[spec])).generate()["t"]["v"].to_list()


class TestRegexColumnsHonourTheSeed:
    def test_the_same_seed_reproduces(self):
        from quivra.generate.models import DataType

        kw = dict(data_type=DataType.STRING, regex_pattern="^[A-Z]{3}$")
        assert _values(**kw) == _values(**kw)

    def test_a_different_seed_differs(self):
        from quivra.generate.models import DataType

        kw = dict(data_type=DataType.STRING, regex_pattern="^[A-Z]{3}$")
        assert _values(seed=1, **kw) != _values(seed=2, **kw)

    def test_the_values_still_match_the_pattern(self):
        import re

        from quivra.generate.models import DataType

        for value in _values(data_type=DataType.STRING, regex_pattern="^[A-Z]{3}$"):
            assert re.fullmatch("[A-Z]{3}", value), value

    def test_the_global_random_state_is_left_alone(self):
        """Seeding the global module must not leak into the rest of the process."""
        import random

        from quivra.generate.models import DataType

        random.seed(123)
        before = random.random()
        _values(data_type=DataType.STRING, regex_pattern="^[A-Z]{3}$")
        random.seed(123)
        assert random.random() == before


class TestNumericColumnsHonourAllowedValues:
    def test_values_come_from_the_declared_set(self):
        from quivra.generate.models import DataType, DistributionType

        values = _values(
            rows=8,
            data_type=DataType.INTEGER,
            min_value=1,
            max_value=100,
            distribution=DistributionType.CATEGORICAL,
            allowed_values=[7, 8, 9],
        )
        assert set(values) <= {7, 8, 9}, values

    def test_it_is_reproducible(self):
        from quivra.generate.models import DataType, DistributionType

        kw = dict(
            rows=8,
            data_type=DataType.INTEGER,
            min_value=1,
            max_value=100,
            distribution=DistributionType.CATEGORICAL,
            allowed_values=[7, 8, 9],
        )
        assert _values(**kw) == _values(**kw)

    def test_unique_draws_without_replacement(self):
        from quivra.generate.models import DataType, DistributionType

        values = _values(
            rows=3,
            data_type=DataType.INTEGER,
            distribution=DistributionType.CATEGORICAL,
            allowed_values=[7, 8, 9],
            unique=True,
        )
        assert sorted(values) == [7, 8, 9]

    def test_asking_for_more_unique_values_than_exist_is_refused(self):
        import pytest as _pytest

        from quivra.generate.models import DataType, DistributionType

        with _pytest.raises(ValueError, match="unique values"):
            _values(
                rows=5,
                data_type=DataType.INTEGER,
                distribution=DistributionType.CATEGORICAL,
                allowed_values=[7, 8],
                unique=True,
            )

    def test_a_unique_float_column_really_is_unique(self):
        """This was a bare `pass` with a comment that collisions are rare."""
        from quivra.generate.models import DataType

        values = _values(
            rows=50, data_type=DataType.FLOAT, min_value=0, max_value=1, unique=True
        )
        assert len(set(values)) == len(values)


class TestUnimplementedOptionsAreNotSilent:
    def test_an_unimplemented_numeric_distribution_warns(self, caplog):
        from quivra.generate.models import DataType, DistributionType

        with caplog.at_level("WARNING"):
            _values(
                data_type=DataType.INTEGER,
                min_value=1,
                max_value=10,
                distribution=DistributionType.EXPONENTIAL,
            )
        assert "does not implement" in caplog.text

    def test_a_distribution_on_a_temporal_column_warns(self, caplog):
        from quivra.generate.models import DataType, DistributionType

        with caplog.at_level("WARNING"):
            _values(data_type=DataType.DATE, distribution=DistributionType.SEQUENCE)
        assert "temporal generator does not implement" in caplog.text

    def test_allowed_values_on_a_boolean_column_warns(self, caplog):
        from quivra.generate.models import DataType

        with caplog.at_level("WARNING"):
            _values(data_type=DataType.BOOLEAN, allowed_values=[True])
        assert "allowed_values" in caplog.text

    def test_the_default_uniform_distribution_is_silent(self, caplog):
        """The warning must not fire for every ordinary column."""
        from quivra.generate.models import DataType

        with caplog.at_level("WARNING"):
            _values(data_type=DataType.DATE)
        assert "does not implement" not in caplog.text
