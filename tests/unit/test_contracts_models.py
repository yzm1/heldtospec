# tests/unit/test_contracts_models.py

import pytest
from pydantic import ValidationError

from quivra.contracts.models import ContractDefinition, ContractFile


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
