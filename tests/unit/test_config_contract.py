import pytest
import yaml
from pydantic import ValidationError

from heldtospec.config.models import DataSourceDefinition, FileSource


def test_datasource_rejects_inert_contract_field():
    yaml_config = """
    name: users
    files:
      - alias: main
        path: users.csv
    contract: contracts/users.yaml
    """

    data = yaml.safe_load(yaml_config)
    with pytest.raises(ValidationError, match="contract"):
        DataSourceDefinition(**data)


def test_datasource_without_contract_field_is_valid():
    yaml_config = """
    name: users
    files:
      - alias: main
        path: users.csv
    """

    data = yaml.safe_load(yaml_config)
    ds = DataSourceDefinition(**data)

    assert ds.name == "users"


def test_file_database_selector_rejects_table_and_query_together():
    with pytest.raises(ValidationError, match="mutually exclusive"):
        FileSource(
            alias="warehouse",
            path="warehouse.duckdb",
            table="orders",
            query="SELECT * FROM orders",
        )
