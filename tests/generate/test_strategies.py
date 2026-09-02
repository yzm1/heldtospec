from datetime import date

import polars as pl
import pytest

from heldtospec.generate.models import ColumnSpec, DataType, DistributionType
from heldtospec.generate.strategies.boolean import BooleanGenerator
from heldtospec.generate.strategies.numeric import NumericGenerator
from heldtospec.generate.strategies.string import StringGenerator
from heldtospec.generate.strategies.temporal import TemporalGenerator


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


def test_numeric_strategy_accepts_quoted_numeric_bounds():
    spec = ColumnSpec(
        name="number",
        data_type=DataType.FLOAT,
        min_value="2.5",
        max_value="3.5",
    )

    values = NumericGenerator(spec, seed=1).generate(10)

    assert all(2.5 <= value <= 3.5 for value in values)


def test_numeric_strategy_rejects_non_numeric_bounds():
    spec = ColumnSpec(
        name="number",
        data_type=DataType.FLOAT,
        min_value="low",
    )

    with pytest.raises(ValueError, match="min_value must be numeric"):
        NumericGenerator(spec).generate(1)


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


def test_temporal_strategy_rejects_numeric_bounds():
    spec = ColumnSpec(name="dt", data_type=DataType.DATE, min_value=0)

    with pytest.raises(TypeError, match="min_value must be an ISO"):
        TemporalGenerator(spec).generate(1)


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
# quietly opted out: the old regex generator drew from the *global* random
# module, not from the seeded generator, so a regex column ignored the seed:
#
#     regex column, same seed twice:
#       ['VWD', 'QIL', 'RBX', 'LEQ'] ['HZZ', 'ENC', 'HYC', 'FKK']
#     reproducible: False
#
# And a numeric column carrying allowed_values fell through to the uniform
# fallback, generating values outside the set it declared - while the string
# strategy honoured the same field all along.


def _values(seed=42, rows=5, **kw):
    from heldtospec.generate.generators import DataGenerator
    from heldtospec.generate.models import ColumnSpec, GenerationPlan, TableSpec

    spec = TableSpec(
        name="t", row_count=rows, seed=seed, columns=[ColumnSpec(name="v", **kw)]
    )
    return DataGenerator(GenerationPlan(tables=[spec])).generate()["t"]["v"].to_list()


class TestRegexColumnsHonourTheSeed:
    def test_the_same_seed_reproduces(self):
        from heldtospec.generate.models import DataType

        kw = dict(data_type=DataType.STRING, regex_pattern="^[A-Z]{3}$")
        assert _values(**kw) == _values(**kw)

    def test_a_different_seed_differs(self):
        from heldtospec.generate.models import DataType

        kw = dict(data_type=DataType.STRING, regex_pattern="^[A-Z]{3}$")
        assert _values(seed=1, **kw) != _values(seed=2, **kw)

    def test_the_values_still_match_the_pattern(self):
        import re

        from heldtospec.generate.models import DataType

        for value in _values(data_type=DataType.STRING, regex_pattern="^[A-Z]{3}$"):
            assert re.fullmatch("[A-Z]{3}", value), value

    def test_the_global_random_state_is_left_alone(self):
        """Seeding the global module must not leak into the rest of the process."""
        import random

        from heldtospec.generate.models import DataType

        random.seed(123)
        before = random.random()
        _values(data_type=DataType.STRING, regex_pattern="^[A-Z]{3}$")
        random.seed(123)
        assert random.random() == before


class TestNumericColumnsHonourAllowedValues:
    def test_values_come_from_the_declared_set(self):
        from heldtospec.generate.models import DataType, DistributionType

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
        from heldtospec.generate.models import DataType, DistributionType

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
        from heldtospec.generate.models import DataType, DistributionType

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

        from heldtospec.generate.models import DataType, DistributionType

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
        from heldtospec.generate.models import DataType

        values = _values(
            rows=50, data_type=DataType.FLOAT, min_value=0, max_value=1, unique=True
        )
        assert len(set(values)) == len(values)


class TestUnimplementedOptionsAreNotSilent:
    def test_exponential_numeric_distribution_is_skewed_and_bounded(self):
        from heldtospec.generate.models import DataType, DistributionType

        values = _values(
            rows=1000,
            data_type=DataType.FLOAT,
            min_value=0,
            max_value=10,
            distribution=DistributionType.EXPONENTIAL,
            distribution_params={"rate": 1.0},
        )
        assert min(values) >= 0
        assert max(values) <= 10
        assert sum(value < 2 for value in values) > 750

    def test_a_distribution_on_a_temporal_column_warns(self, caplog):
        from heldtospec.generate.models import DataType, DistributionType

        with caplog.at_level("WARNING"):
            _values(data_type=DataType.DATE, distribution=DistributionType.SEQUENCE)
        assert "temporal generator does not implement" in caplog.text

    def test_allowed_values_on_a_temporal_column_are_honoured(self, caplog):
        from heldtospec.generate.models import DataType

        with caplog.at_level("WARNING"):
            values = _values(
                rows=20,
                data_type=DataType.DATE,
                allowed_values=["2024-01-01", "2024-01-02"],
            )
        assert {value.isoformat() for value in values} <= {"2024-01-01", "2024-01-02"}
        assert "allowed_values" not in caplog.text

    def test_unique_temporal_allowed_values_are_sampled_without_replacement(self):
        from heldtospec.generate.models import DataType

        values = _values(
            rows=2,
            data_type=DataType.DATETIME,
            allowed_values=["2024-01-01T01:00:00", "2024-01-02T02:00:00"],
            unique=True,
        )
        assert len(set(values)) == 2

    def test_the_default_uniform_distribution_is_silent(self, caplog):
        """The warning must not fire for every ordinary column."""
        from heldtospec.generate.models import DataType

        with caplog.at_level("WARNING"):
            _values(data_type=DataType.DATE)
        assert "does not implement" not in caplog.text


# --- `unique` was read by one strategy of four --------------------------------
#
#     integer  plain          unique=True -> 20/20 distinct  OK
#     string   allowed_values unique=True ->  3/20 distinct  DUPLICATES
#     boolean  plain          unique=True ->  2/20 distinct  DUPLICATES
#
# `generate/planner.py` sets `unique=True` for any column carrying
# `primary_key_valid`, `unique_key_check` or `column_uniqueness_percentage`, so
# a config asking heldtospec to generate a key column got no guarantee that it was
# one - and heldtospec generated data that failed heldtospec's own check.


class TestUniqueIsHonouredByEveryStrategy:
    def test_a_unique_string_column_draws_without_replacement(self):
        from heldtospec.generate.models import DataType

        values = _values(
            rows=5,
            data_type=DataType.STRING,
            allowed_values=["a", "b", "c", "d", "e"],
            unique=True,
        )
        assert sorted(values) == ["a", "b", "c", "d", "e"]

    def test_a_unique_string_column_from_too_small_a_set_is_refused(self):
        from heldtospec.generate.models import DataType

        with pytest.raises(ValueError, match="unique"):
            _values(
                rows=20,
                data_type=DataType.STRING,
                allowed_values=["a", "b", "c"],
                unique=True,
            )

    def test_a_unique_random_string_column_is_distinct(self):
        from heldtospec.generate.models import DataType

        values = _values(rows=200, data_type=DataType.STRING, unique=True)
        assert len(set(values)) == 200

    def test_a_unique_random_string_column_with_no_room_is_refused(self):
        """Two one-character strings cannot fill twenty rows."""
        from heldtospec.generate.models import DataType

        with pytest.raises(ValueError, match="too small"):
            _values(
                rows=20,
                data_type=DataType.STRING,
                unique=True,
                distribution_params={"min_len": 1, "max_len": 1, "chars": "ab"},
            )

    def test_a_unique_regex_column_is_distinct(self):
        from heldtospec.generate.models import DataType

        values = _values(
            rows=20,
            data_type=DataType.STRING,
            regex_pattern="^[A-Z]{6}$",
            unique=True,
        )
        assert len(set(values)) == 20

    def test_a_unique_boolean_column_beyond_two_rows_is_refused(self):
        from heldtospec.generate.models import DataType

        with pytest.raises(ValueError, match="only two possible values"):
            _values(rows=20, data_type=DataType.BOOLEAN, unique=True)

    def test_a_unique_boolean_column_of_two_rows_is_both_values(self):
        from heldtospec.generate.models import DataType

        assert sorted(_values(rows=2, data_type=DataType.BOOLEAN, unique=True)) == [
            False,
            True,
        ]

    def test_a_unique_date_column_over_a_narrow_range_is_refused(self):
        """A two-day span holds three dates, however many rows are asked for."""
        from heldtospec.generate.models import DataType

        with pytest.raises(ValueError, match="too small"):
            _values(
                rows=20,
                data_type=DataType.DATE,
                min_value="2024-01-01",
                max_value="2024-01-03",
                unique=True,
            )

    def test_a_unique_datetime_column_is_distinct(self):
        from heldtospec.generate.models import DataType

        values = _values(
            rows=50,
            data_type=DataType.DATETIME,
            min_value="2024-01-01",
            max_value="2025-01-01",
            unique=True,
        )
        assert len(set(values)) == 50

    def test_every_strategy_reads_unique(self):
        """The drift guard: `grep -rn "\\.unique" strategies/` found one file."""
        import pathlib

        root = pathlib.Path("src/heldtospec/generate/strategies")
        blind = [
            path.name
            for path in sorted(root.glob("*.py"))
            if path.name != "__init__.py"
            and "unique" not in path.read_text(encoding="utf-8")
        ]
        assert not blind, f"strategies that never read `unique`: {blind}"


class TestUniqueDoesNotFlattenTheDistribution:
    """Uniqueness used to throw the generated data away and redraw uniformly.

        sequence unique=False -> [100, 101, 102, 103, 104, 105, 106, 107]
        sequence unique=True  -> [775, 833, 226, 894, 577, 622, 681, 939]
        fixed    unique=True  -> [775, 833, 226, 894, 577, 622, 681, 939]

    which is the "byte-identical to UNIFORM" shape `warn_unsupported` exists to
    prevent, reintroduced one branch further down.
    """

    def test_a_unique_sequence_is_still_a_sequence(self):
        from heldtospec.generate.models import DataType, DistributionType

        values = _values(
            rows=8,
            data_type=DataType.INTEGER,
            min_value=1,
            max_value=1000,
            distribution=DistributionType.SEQUENCE,
            distribution_params={"start": 100, "step": 1},
            unique=True,
        )
        assert values == [100, 101, 102, 103, 104, 105, 106, 107]

    def test_a_unique_fixed_column_beyond_one_row_is_refused(self):
        from heldtospec.generate.models import DataType, DistributionType

        with pytest.raises(ValueError, match="cannot be both"):
            _values(
                rows=8,
                data_type=DataType.INTEGER,
                min_value=1,
                max_value=1000,
                distribution=DistributionType.FIXED,
                distribution_params={"value": 42},
                unique=True,
            )

    def test_a_unique_normal_column_keeps_its_bell_shape(self):
        import statistics

        from heldtospec.generate.models import DataType, DistributionType

        kw = dict(
            rows=60,
            data_type=DataType.INTEGER,
            min_value=0,
            max_value=1000,
            distribution=DistributionType.NORMAL,
            distribution_params={"mean": 500, "std": 120},
        )
        unique_values = _values(unique=True, **kw)
        assert len(set(unique_values)) == 60
        # A uniform draw over [0, 1000] has a standard deviation near 289; a
        # normal one with std=120 stays well under that. Redrawing uniformly
        # (the old behaviour) put this above 250.
        assert statistics.stdev(unique_values) < 200

    def test_the_distributions_no_longer_return_identical_arrays(self):
        from heldtospec.generate.models import DataType, DistributionType

        sequence = _values(
            rows=6,
            data_type=DataType.INTEGER,
            min_value=1,
            max_value=1000,
            distribution=DistributionType.SEQUENCE,
            distribution_params={"start": 100, "step": 1},
            unique=True,
        )
        normal = _values(
            rows=6,
            data_type=DataType.INTEGER,
            min_value=1,
            max_value=1000,
            distribution=DistributionType.NORMAL,
            distribution_params={"mean": 500, "std": 120},
            unique=True,
        )
        assert sequence != normal


class TestUniqueDrawingTerminates:
    def test_a_degenerate_float_range_raises_rather_than_hanging(self):
        """`while value in seen: redraw` never left this loop.

        A config of `column_uniqueness_percentage` with `column_min: {min: 5}`
        and `column_max: {max: 5}` made `heldtospec generate` run forever: no
        output, no error, no progress.
        """
        from heldtospec.generate.models import DataType

        with pytest.raises(ValueError, match="too small"):
            _values(
                rows=5,
                data_type=DataType.FLOAT,
                min_value=5,
                max_value=5,
                unique=True,
            )

    def test_the_message_says_how_many_it_managed(self):
        from heldtospec.generate.models import DataType

        with pytest.raises(ValueError, match="beyond the 1 already drawn"):
            _values(
                rows=5, data_type=DataType.FLOAT, min_value=5, max_value=5, unique=True
            )


class TestSequenceLengthAndBounds:
    def test_a_float_step_returns_exactly_the_rows_asked_for(self):
        """`np.arange(start, start + count * step, step)` returned four.

        A column handing back more rows than the table asked for makes
        `pl.DataFrame` raise a shape error naming neither column nor reason.
        """
        from heldtospec.generate.models import DataType, DistributionType

        values = _values(
            rows=3,
            data_type=DataType.FLOAT,
            min_value=0,
            max_value=100,
            distribution=DistributionType.SEQUENCE,
            distribution_params={"start": 1, "step": 0.1},
        )
        assert len(values) == 3

    def test_a_zero_step_is_refused_with_a_readable_message(self):
        """numpy raised a bare ZeroDivisionError from inside its own code."""
        from heldtospec.generate.models import DataType, DistributionType

        with pytest.raises(ValueError, match="non-zero step"):
            _values(
                rows=5,
                data_type=DataType.INTEGER,
                min_value=0,
                max_value=100,
                distribution=DistributionType.SEQUENCE,
                distribution_params={"start": 0, "step": 0},
            )

    def test_a_sequence_leaving_its_declared_range_says_so(self, caplog):
        from heldtospec.generate.models import DataType, DistributionType

        with caplog.at_level("WARNING"):
            values = _values(
                rows=100,
                data_type=DataType.INTEGER,
                min_value=0,
                max_value=10,
                distribution=DistributionType.SEQUENCE,
                distribution_params={"start": 0, "step": 1},
            )
        assert max(values) == 99
        assert "leaves its declared range" in caplog.text


class TestBooleanProbabilityIsValidated:
    """`ColumnSpec.null_probability` is bounded by pydantic and carries a
    comment about `null_probability: 5` - the natural way to write "5%" -
    being accepted silently. `true_probability` lives in `distribution_params`,
    which pydantic cannot bound, and made exactly the same mistake."""

    def test_a_percentage_written_as_fifty_is_refused(self):
        from heldtospec.generate.models import DataType

        with pytest.raises(ValueError, match="write 0.5"):
            _values(
                rows=6,
                data_type=DataType.BOOLEAN,
                distribution_params={"true_probability": 50},
            )

    def test_a_negative_probability_is_refused(self):
        from heldtospec.generate.models import DataType

        with pytest.raises(ValueError, match="between 0 and 1"):
            _values(
                rows=6,
                data_type=DataType.BOOLEAN,
                distribution_params={"true_probability": -0.5},
            )

    def test_a_probability_of_one_is_allowed(self):
        from heldtospec.generate.models import DataType

        assert (
            _values(
                rows=6,
                data_type=DataType.BOOLEAN,
                distribution_params={"true_probability": 1.0},
            )
            == [True] * 6
        )

    def test_allowed_values_on_a_boolean_column_is_honoured(self):
        """This used to warn that the option was unimplemented. It is how the
        planner recognises a boolean column, so it had to be implemented."""
        from heldtospec.generate.models import DataType

        assert (
            _values(rows=6, data_type=DataType.BOOLEAN, allowed_values=[True])
            == [True] * 6
        )

    def test_a_non_boolean_allowed_value_is_refused(self):
        from heldtospec.generate.models import DataType

        with pytest.raises(ValueError, match="boolean column"):
            _values(rows=6, data_type=DataType.BOOLEAN, allowed_values=["yes", "no"])


class TestUniqueIntegersDoNotMaterialiseTheirRange:
    def test_a_wide_range_is_not_allocated(self, monkeypatch):
        """`np.arange(min, max + 1)` built the whole range to pick a few out of
        it - 385 MiB to draw 5 integers from [1, 50_000_000]."""
        import numpy as np

        from heldtospec.generate.models import ColumnSpec, DataType
        from heldtospec.generate.strategies import numeric as numeric_module

        real_arange = np.arange

        def guarded(*args, **kwargs):
            result = real_arange(*args, **kwargs)
            assert result.size <= 1_000_000, (
                f"materialised an array of {result.size} elements"
            )
            return result

        monkeypatch.setattr(numeric_module.np, "arange", guarded)
        spec = ColumnSpec(
            name="id",
            data_type=DataType.INTEGER,
            min_value=1,
            max_value=50_000_000,
            unique=True,
        )
        values = numeric_module.NumericGenerator(spec, seed=1).generate(5)
        assert len(set(values)) == 5
