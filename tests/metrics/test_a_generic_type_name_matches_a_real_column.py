"""`type: datetime` has to match a column that is `Datetime(time_unit='us')`.

A polars dtype carries its parameters in its name -- `Datetime(time_unit='us',
time_zone=None)`, `List(Int64)`, `Struct({'a': Int64})`, `Duration(time_unit=
'us')`. A contract written by `heldtospec contract init` carries the generic
name instead, because that is what `infer.dtype_mapper.map_polars_dtype`
produces. Comparing the two as strings meant the tool's own round trip failed:
init wrote `type: datetime`, verify read it back, and reported
`schema_match 0.0` on the file it had just written.

`_types_match` fixes that by falling back to the *base* type when the expected
name carries no parameters of its own -- and the guard that decides which of
those two readings applies was undefended. Inverting it makes a bare name stop
matching a parameterised column, which restores the original bug exactly, for
the four dtypes that have parameters and no others.

So the four are named here, one row each, rather than tested through whichever
dtype a fixture happened to use. `Int64` and `String` cannot see this bug at
all: their `str(dtype)` has no parentheses, so both readings agree and they
passed throughout.

The other half of the contract matters just as much. An expected name that
*does* carry parameters is compared in full, so `datetime(time_unit='ns')`
still refuses a microsecond column. Pinning a unit has to remain possible, or
the fix for the generic case would have quietly made every parameterisation
unenforceable.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import polars as pl
import pytest

from heldtospec.metrics.schema_checks import SchemaMatch, _types_match, schema_drift

#: The dtypes whose `str()` carries parameters -- the only ones that can tell
#: the two readings apart.
PARAMETERISED = [
    ("datetime", "Datetime(time_unit='us', time_zone=None)"),
    ("duration", "Duration(time_unit='us')"),
    ("list", "List(Int64)"),
    ("struct", "Struct({'a': Int64})"),
]

#: Dtypes whose `str()` is a bare name. Included to show what the fix does
#: *not* change.
PLAIN = [("int64", "Int64"), ("string", "String"), ("boolean", "Boolean")]


class TestABareNameAgainstARealDtype:
    @pytest.mark.parametrize(("declared", "actual"), PARAMETERISED)
    def test_the_generic_name_matches_the_parameterised_column(
        self, declared: str, actual: str
    ):
        assert _types_match(declared, actual) is True

    @pytest.mark.parametrize(("declared", "actual"), PLAIN)
    def test_a_dtype_with_no_parameters_matches_as_it_always_did(
        self, declared: str, actual: str
    ):
        assert _types_match(declared, actual) is True

    def test_a_bare_name_does_not_match_a_different_type(self):
        """Non-vacuity: the fallback compares base types, it does not accept
        everything."""
        assert _types_match("datetime", "Duration(time_unit='us')") is False
        assert _types_match("list", "Struct({'a': Int64})") is False
        assert _types_match("int64", "String") is False


class TestADeclaredParameterisationIsStillEnforced:
    def test_the_wrong_time_unit_is_refused(self):
        assert (
            _types_match(
                "datetime(time_unit='ns')", "Datetime(time_unit='us', time_zone=None)"
            )
            is False
        )

    def test_the_right_one_is_accepted(self):
        assert (
            _types_match(
                "datetime(time_unit='us', time_zone=none)",
                "Datetime(time_unit='us', time_zone=None)",
            )
            is True
        )

    def test_the_comparison_ignores_case(self):
        assert _types_match("DATETIME", "Datetime(time_unit='us', time_zone=None)")
        assert _types_match("Int64", "int64")


class TestThroughTheMetricItself:
    """The round trip that was broken, run end to end."""

    FRAME = pl.LazyFrame(
        {
            "ts": [datetime(2026, 1, 1)],
            "elapsed": [timedelta(hours=1)],
            "tags": [[1, 2]],
            "id": [1],
        }
    )

    def test_a_contract_of_generic_names_matches_the_frame_it_describes(self):
        result = SchemaMatch()(
            self.FRAME,
            expected_schema={
                "ts": "datetime",
                "elapsed": "duration",
                "tags": "list",
                "id": "int64",
            },
        )

        assert result.value == 1.0, "1.0 is the good outcome for schema_match"

    def test_a_contract_pinning_the_wrong_unit_does_not(self):
        result = SchemaMatch()(
            self.FRAME,
            expected_schema={
                "ts": "datetime(time_unit='ns')",
                "elapsed": "duration",
                "tags": "list",
                "id": "int64",
            },
        )

        assert result.value == 0.0


def test_an_empty_reference_schema_is_refused_before_any_arithmetic():
    """Why the drift score's `all_cols > 0` guard cannot be reached.

    The denominator is the size of the union of the reference and current
    column sets, and a non-empty reference makes it at least one. `schema_drift`
    refuses an empty reference outright, so the union is never empty and the
    guard is always true -- which is recorded here rather than left as an
    unexplained survivor in the mutation report.
    """
    with pytest.raises(ValueError, match="reference_schema cannot be empty"):
        schema_drift(pl.LazyFrame({"a": [1]}), reference_schema={})
