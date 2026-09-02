"""`generate_contract` must not assert things its own source data contradicts.

Two defects, both producing a contract that disagrees with the data it was
generated from.

The null tolerance was a constant - 0.0 / 0.01 / 0.05 by strictness - whatever
the data looked like. So `heldtospec contract init` on a column that is half null
wrote the opposite of what it had just measured::

    observed null fraction per column: {'id': 0.0, 'amount': 0.5}
    sla:
      completeness:
        max_null_percentage: 0.01

And `allowed_values` was copied for every column, including near-unique ones,
so a primary key came out as both unique and a closed six-value enum::

    - name: id
      unique: true
      allowed_values: [1, 2, 3, 4, 5, 6]

which together cap the table at six rows for the life of the contract. The
profiler offers `allowed_values` for any column with <= 50 distinct values when
the sample has under 100 rows, which is exactly when a primary key looks
categorical.

Neither was caught because nothing enforces `max_null_percentage` at all - see
the SLA finding against contracts/mapper.py.
"""

import polars as pl
import pytest


@pytest.fixture
def half_null_frame():
    """`amount` is 50% null; `id` is fully unique; `grp` is a real enum."""
    return pl.DataFrame(
        {
            "id": [1, 2, 3, 4, 5, 6],
            "grp": ["a", "a", "a", "b", "b", "b"],
            "amount": [1.0, None, 3.0, None, 5.0, None],
        }
    )


def _contract(df, strictness="moderate"):
    from heldtospec.contracts.generator import generate_contract
    from heldtospec.infer import SchemaInferer

    return generate_contract(SchemaInferer().infer(df), name="t", strictness=strictness)


class TestTheSlaMatchesTheObservedData:
    @pytest.mark.parametrize("strictness", ["strict", "moderate", "relaxed"])
    def test_the_null_tolerance_is_never_below_what_was_observed(
        self, half_null_frame, strictness
    ):
        contract = _contract(half_null_frame, strictness)
        observed = max(
            half_null_frame[c].null_count() / len(half_null_frame)
            for c in half_null_frame.columns
        )
        assert contract.sla.completeness.max_null_percentage >= observed, (
            f"{strictness}: contract asserts "
            f"{contract.sla.completeness.max_null_percentage} nulls but the data "
            f"it profiled has {observed}"
        )

    def test_strictness_still_orders_the_tolerances(self, half_null_frame):
        tolerances = [
            _contract(half_null_frame, s).sla.completeness.max_null_percentage
            for s in ("strict", "moderate", "relaxed")
        ]
        assert tolerances[0] < tolerances[1] < tolerances[2]

    def test_clean_data_is_unaffected(self):
        """The familiar 0.0 / 0.01 / 0.05 for data with no nulls."""
        clean = pl.DataFrame({"id": [1, 2, 3], "amount": [1.0, 2.0, 3.0]})
        assert _contract(clean, "strict").sla.completeness.max_null_percentage == 0.0
        assert _contract(clean, "moderate").sla.completeness.max_null_percentage == 0.01
        assert _contract(clean, "relaxed").sla.completeness.max_null_percentage == 0.05

    def test_the_tolerance_never_exceeds_one(self):
        all_null = pl.DataFrame({"a": [None, None, None]}, schema={"a": pl.Float64})
        contract = _contract(all_null, "relaxed")
        assert contract.sla.completeness.max_null_percentage <= 1.0


class TestNoColumnIsBothUniqueAndAnEnum:
    def test_a_unique_column_gets_no_allowed_values(self, half_null_frame):
        contract = _contract(half_null_frame)
        contradictory = [
            col.name
            for col in contract.data_schema.columns
            if col.unique and col.allowed_values
        ]
        assert not contradictory, (
            f"{contradictory} are marked unique and pinned to a closed value set, "
            "which caps the table's row count forever"
        )

    def test_a_genuine_enum_keeps_its_values(self, half_null_frame):
        """The risk of the fix is dropping enums that were correct."""
        contract = _contract(half_null_frame)
        grp = next(c for c in contract.data_schema.columns if c.name == "grp")
        assert grp.unique is False
        assert sorted(grp.allowed_values) == ["a", "b"]

    def test_the_id_column_is_still_marked_unique(self, half_null_frame):
        contract = _contract(half_null_frame)
        col_id = next(c for c in contract.data_schema.columns if c.name == "id")
        assert col_id.unique is True
