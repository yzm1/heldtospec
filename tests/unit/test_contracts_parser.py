import pytest
import yaml

from heldtospec.contracts.parser import load_contract
from heldtospec.errors import ConfigError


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


# --- Added by the contracts/parser.py audit ---------------------------------
#
# An empty contract file, a comments-only one, and one whose top level is a
# list all reached `ContractFile(**data)` and surfaced as Python internals:
#
#   TypeError: ContractFile() argument after ** must be a mapping, not NoneType
#   TypeError: ContractFile() argument after ** must be a mapping, not list
#
# none of which mentions the contract, the file, or what was wrong with it.


class TestUnusableFilesAreReportedClearly:
    def test_an_empty_file(self, tmp_path):
        from heldtospec.contracts.parser import load_contract
        from heldtospec.errors import ConfigError

        path = tmp_path / "empty.yaml"
        path.write_text("", encoding="utf-8")
        with pytest.raises(ConfigError, match="empty"):
            load_contract(path)

    def test_a_comments_only_file(self, tmp_path):
        from heldtospec.contracts.parser import load_contract
        from heldtospec.errors import ConfigError

        path = tmp_path / "c.yaml"
        path.write_text("# nothing here\n", encoding="utf-8")
        with pytest.raises(ConfigError, match="empty"):
            load_contract(path)

    def test_a_list_at_the_top_level(self, tmp_path):
        from heldtospec.contracts.parser import load_contract
        from heldtospec.errors import ConfigError

        path = tmp_path / "c.yaml"
        path.write_text("- a\n- b\n", encoding="utf-8")
        with pytest.raises(ConfigError, match="must be a mapping") as exc:
            load_contract(path)
        assert "argument after **" not in str(exc.value)

    def test_the_error_names_the_file(self, tmp_path):
        from heldtospec.contracts.parser import load_contract
        from heldtospec.errors import ConfigError

        path = tmp_path / "typo.yaml"
        path.write_text(
            "contract:\n  name: s\n  version: '1'\n  schema:\n    columns: []\n"
            "  nonsense: 1\n",
            encoding="utf-8",
        )
        with pytest.raises(ConfigError) as exc:
            load_contract(path)
        assert "typo.yaml" in str(exc.value)

    def test_a_valid_contract_still_loads_from_a_dict(self):
        from heldtospec.contracts.parser import load_contract

        data = {
            "contract": {
                "name": "s",
                "version": "1",
                "schema": {"columns": [{"name": "a", "type": "int"}]},
            }
        }
        assert load_contract(data).contract.name == "s"
