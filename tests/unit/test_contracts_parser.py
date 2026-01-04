from pathlib import Path

import pytest
import yaml

from quivra.contracts.parser import load_contract
from quivra.errors import ConfigError


def test_load_contract_from_dict():
    data = {
        "contract": {
            "name": "orders",
            "version": "1.0.0",
            "schema": {"columns": [{"name": "id", "type": "Int64"}]},
        }
    }
    cf = load_contract(data)
    assert cf.contract.name == "orders"
    assert len(cf.contract.data_schema.columns) == 1


def test_load_contract_from_file(tmp_path):
    data = {
        "contract": {
            "name": "users",
            "version": "1.0.0",
            "schema": {"columns": [{"name": "user_id", "type": "String"}]},
        }
    }
    f = tmp_path / "contract.yaml"
    with open(f, "w") as file:
        yaml.dump(data, file)

    cf = load_contract(f)
    assert cf.contract.name == "users"
    assert cf.contract.data_schema.columns[0].name == "user_id"


def test_load_contract_file_not_found():
    with pytest.raises(FileNotFoundError):
        load_contract("non_existent.yaml")


def test_load_contract_invalid_yaml(tmp_path):
    f = tmp_path / "bad.yaml"
    f.write_text("contract: { name: [unclosed list }")

    with pytest.raises(ConfigError, match="Invalid YAML"):
        load_contract(f)


def test_load_contract_validation_error():
    data = {"contract": {}}  # Missing required fields
    with pytest.raises(ConfigError, match="Contract validation failed"):
        load_contract(data)
