import pytest
import yaml
from quivra.config.models import DataSourceDefinition

def test_datasource_contract_field():
    yaml_config = """
    name: users
    files:
      - alias: main
        path: users.csv
    contract: contracts/users.yaml
    """
    
    data = yaml.safe_load(yaml_config)
    ds = DataSourceDefinition(**data)
    
    assert ds.name == "users"
    assert ds.contract == "contracts/users.yaml"

def test_datasource_contract_optional():
    yaml_config = """
    name: users
    files:
      - alias: main
        path: users.csv
    """
    
    data = yaml.safe_load(yaml_config)
    ds = DataSourceDefinition(**data)
    
    assert ds.contract is None
