"""`contract init` wrote contracts that `contract verify` rejected.

`schema_match` compared the declared type against `str(dtype).lower()`, and a
real column's dtype carries its parameters - `Datetime(time_unit='us',
time_zone=None)`, `List(Int64)`, `Struct({'a': Int64})`. Nothing writing a
generic name could match them, and `infer.dtype_mapper.map_polars_dtype` writes
generic names:

    $ heldtospec contract init ts.parquet -o c.yaml     # created_at: type: datetime
    $ heldtospec contract verify c.yaml ts.parquet
    ERROR Threshold violation: schema_match: 0.0 eq 1.0   exit=3

Four of fourteen real column types were affected. Enum and Decimal passed only
by accident: `map_polars_dtype` falls through to `str(dtype).lower()` for them,
which is exactly what the comparison used.
"""

import datetime as dt

import polars as pl
import pytest

from heldtospec.infer.dtype_mapper import map_polars_dtype
from heldtospec.metrics.schema_checks import _types_match


@pytest.fixture
def every_dtype():
    return pl.DataFrame(
        {
            "i": [1],
            "f": [1.0],
            "b": [True],
            "s": ["x"],
            "date": [dt.date(2024, 1, 1)],
            "dtm": [dt.datetime(2024, 1, 1)],
            "dur": pl.Series([1], dtype=pl.Duration),
            "t": [dt.time(1, 2)],
            "lst": [[1, 2]],
            "st": [{"a": 1}],
            "cat": pl.Series(["a"], dtype=pl.Categorical),
            "en": pl.Series(["a"], dtype=pl.Enum(["a", "b"])),
            "dec": pl.Series([1], dtype=pl.Decimal(10, 2)),
            "bin": pl.Series([b"x"], dtype=pl.Binary),
        }
    )


class TestWhatInferenceWritesIsWhatVerificationAccepts:
    def test_every_real_column_type_round_trips(self, every_dtype):
        mismatches = {
            col: (map_polars_dtype(every_dtype[col].dtype), str(every_dtype[col].dtype))
            for col in every_dtype.columns
            if not _types_match(
                map_polars_dtype(every_dtype[col].dtype), str(every_dtype[col].dtype)
            )
        }
        assert not mismatches, f"inferred types verification rejects: {mismatches}"

    @pytest.mark.parametrize("col", ["dtm", "dur", "lst", "st"])
    def test_the_four_that_used_to_fail(self, every_dtype, col):
        """Named individually so a regression says which one came back."""
        dtype = every_dtype[col].dtype
        assert _types_match(map_polars_dtype(dtype), str(dtype))


class TestTypeMatching:
    def test_a_bare_name_matches_any_parameterisation(self):
        assert _types_match("datetime", "Datetime(time_unit='us', time_zone=None)")
        assert _types_match("list", "List(Int64)")
        assert _types_match("struct", "Struct({'a': Int64})")

    def test_a_parameterised_expectation_still_pins(self):
        """Someone who writes the time unit means it."""
        assert not _types_match(
            "datetime(time_unit='ns')", "Datetime(time_unit='us', time_zone=None)"
        )
        assert _types_match(
            "datetime(time_unit='us', time_zone=None)",
            "Datetime(time_unit='us', time_zone=None)",
        )

    def test_aliases_still_resolve(self):
        for alias in ("int", "i64", "integer", "Int64"):
            assert _types_match(alias, "Int64"), alias

    @pytest.mark.parametrize(
        "expected,actual",
        [
            ("string", "Int64"),
            ("integer", "String"),
            ("datetime", "Duration(time_unit='us')"),
            ("list", "Struct({'a': Int64})"),
            ("duration", "Datetime(time_unit='us', time_zone=None)"),
        ],
    )
    def test_unrelated_types_still_mismatch(self, expected, actual):
        """The risk of a looser comparison is accepting anything."""
        assert not _types_match(expected, actual)


class TestDurationIsNotADatetime:
    def test_it_maps_to_its_own_name(self):
        assert map_polars_dtype(pl.Duration) == "duration"

    def test_a_datetime_still_maps_to_datetime(self):
        assert map_polars_dtype(pl.Datetime) == "datetime"


class TestTheContractRoundTripEndToEnd:
    def _frame(self):
        return pl.DataFrame(
            {
                "id": [1, 2],
                "created_at": [dt.datetime(2024, 1, 1), dt.datetime(2024, 1, 2)],
                "elapsed": pl.Series([1, 2], dtype=pl.Duration),
                "tags": [[1], [2]],
            }
        )

    def test_a_generated_contract_verifies_against_its_own_data(self, tmp_path):
        from heldtospec.contracts.generator import generate_contract
        from heldtospec.infer.engine import SchemaInferer
        from heldtospec.infer.strategy import InferenceStrategy
        from heldtospec.metrics.schema_checks import SchemaMatch

        df = self._frame()
        schema = SchemaInferer(strategy=InferenceStrategy.STRICT).infer(df)
        contract = generate_contract(schema, name="probe", strictness="moderate")
        expected = {c.name: c.type for c in contract.data_schema.columns}

        result = SchemaMatch()(df.lazy(), expected_schema=expected)
        assert result.value == 1.0, (
            f"a contract generated from this frame does not match it: {result.details}"
        )

    def test_a_genuinely_wrong_contract_is_still_rejected(self, tmp_path):
        """The guard against fixing this by accepting everything."""
        from heldtospec.metrics.schema_checks import SchemaMatch

        df = self._frame()
        result = SchemaMatch()(
            df.lazy(), expected_schema={"id": "string", "created_at": "datetime"}
        )
        assert result.value == 0.0
