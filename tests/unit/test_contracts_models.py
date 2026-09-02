# tests/unit/test_contracts_models.py

import pytest
from pydantic import ValidationError

from heldtospec.contracts.models import ContractDefinition, ContractFile


def test_basic_contract():
    data = {
        "contract": {
            "name": "orders",
            "version": "1.0.0",
            "owner": {"team": "checkout"},
            "schema": {
                "columns": [
                    {"name": "id", "type": "Int64", "nullable": False, "unique": True}
                ]
            },
        }
    }

    cf = ContractFile(**data)
    assert cf.contract.name == "orders"
    assert cf.contract.owner.team == "checkout"
    assert len(cf.contract.data_schema.columns) == 1
    col = cf.contract.data_schema.columns[0]
    assert col.name == "id"
    assert col.unique is True


def test_sla_definition():
    data = {
        "contract": {
            "name": "orders",
            "version": "1.0.0",
            "schema": {"columns": []},
            "sla": {
                "freshness": {"max_age": "24h", "timestamp_column": "ts"},
                "quality": {"min_validity": 0.95},
            },
        }
    }
    cf = ContractFile(**data)
    assert cf.contract.sla.freshness.max_age == "24h"
    assert cf.contract.sla.quality.min_validity == 0.95


def test_validation_error():
    data = {
        "contract": {
            "name": "orders",
            # Missing version and schema
        }
    }
    with pytest.raises(ValidationError):
        ContractFile(**data)


# --- Added by the contracts/models.py audit ---------------------------------
#
# Only ColumnConstraint forbade unknown keys, so a contract - a published
# promise - silently dropped every constraint its author mistyped:
#
#     nullible: false            -> column stayed nullable
#     uniqe: true                -> column was not unique
#     max_null_percantage: 0.01  -> no null SLA at all
#     ownr: {team: x}            -> no owner
#
# And `max_null_percentage` was unbounded, so writing 50 for "50%" - the
# natural mistake - produced a limit of 5000 against a metric that reports
# 0-100, an SLA that could never be violated.

import pytest as _pytest


class TestTyposAreRejected:
    @_pytest.mark.parametrize(
        "payload,bad_key",
        [
            (
                {
                    "name": "s",
                    "version": "1",
                    "schema": {
                        "columns": [{"name": "a", "type": "int", "nullible": False}]
                    },
                },
                "nullible",
            ),
            (
                {
                    "name": "s",
                    "version": "1",
                    "schema": {
                        "columns": [{"name": "a", "type": "int", "uniqe": True}]
                    },
                },
                "uniqe",
            ),
            (
                {
                    "name": "s",
                    "version": "1",
                    "schema": {"columns": []},
                    "sla": {"completeness": {"max_null_percantage": 0.01}},
                },
                "max_null_percantage",
            ),
            (
                {
                    "name": "s",
                    "version": "1",
                    "schema": {"columns": []},
                    "ownr": {"team": "x"},
                },
                "ownr",
            ),
        ],
    )
    def test_an_unknown_key_is_named(self, payload, bad_key):
        from pydantic import ValidationError

        with _pytest.raises(ValidationError) as exc:
            ContractDefinition.model_validate(payload)
        assert bad_key in str(exc.value)

    def test_a_correct_contract_still_loads(self):

        contract = ContractDefinition.model_validate(
            {
                "name": "s",
                "version": "1",
                "schema": {
                    "columns": [{"name": "a", "type": "int", "nullable": False}]
                },
                "sla": {"completeness": {"max_null_percentage": 0.5}},
                "owner": {"team": "x"},
            }
        )
        assert contract.data_schema.columns[0].nullable is False
        assert contract.sla.completeness.max_null_percentage == 0.5


class TestPercentageFieldsAreBounded:
    def test_a_percentage_written_as_fifty_is_rejected(self):
        """0-1, not 0-100. Unbounded it became a limit of 5000."""
        from pydantic import ValidationError

        from heldtospec.contracts.models import CompletenessSLA

        with _pytest.raises(ValidationError):
            CompletenessSLA(max_null_percentage=50)

    def test_a_fraction_is_accepted(self):
        from heldtospec.contracts.models import CompletenessSLA

        assert CompletenessSLA(max_null_percentage=0.5).max_null_percentage == 0.5

    def test_min_validity_is_bounded(self):
        from pydantic import ValidationError

        from heldtospec.contracts.models import QualitySLA

        with _pytest.raises(ValidationError):
            QualitySLA(min_validity=99)

    def test_negative_min_rows_is_rejected(self):
        from pydantic import ValidationError

        from heldtospec.contracts.models import CompletenessSLA

        with _pytest.raises(ValidationError):
            CompletenessSLA(min_rows=-1)
