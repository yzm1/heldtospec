# tests/unit/test_config_v2.py

import pytest
from pydantic import ValidationError
from quivra.config.v2.models import RootConfigV2, DatasetDefinition, CheckDefinition

def test_basic_v2_config():
    config_data = {
        "version": "2",
        "datasets": {
            "orders": {
                "source": "data/orders.parquet"
            }
        },
        "checks": {
            "row_count_check": {
                "dataset": "orders",
                "metric": "row_count",
                "expect": {"min": 100}
            }
        }
    }
    
    config = RootConfigV2(**config_data)
    assert config.version == "2"
    assert "orders" in config.datasets
    assert config.datasets["orders"].source == "data/orders.parquet"
    assert "row_count_check" in config.checks
    assert config.checks["row_count_check"].metric == "row_count"
    assert config.checks["row_count_check"].expect.min == 100

def test_dataset_validation():
    # Missing source and join
    with pytest.raises(ValidationError):
        DatasetDefinition()
        
    # Both source and join
    with pytest.raises(ValidationError):
        DatasetDefinition(source="file.csv", join={"left": "a", "right": "b", "on": "id"})

def test_complex_check():
    config_data = {
        "version": "2",
        "datasets": {"ds": {"source": "s.csv"}},
        "checks": {
            "col_check": {
                "dataset": "ds",
                "scope": "each_column",
                "by_column": {
                    "id": {
                        "metrics": ["completeness", "uniqueness"],
                        "expect": {
                            "completeness": {"min": 0.99},
                            "uniqueness": {"eq": 1.0}
                        }
                    }
                }
            }
        }
    }
    config = RootConfigV2(**config_data)
    check = config.checks["col_check"]
    assert check.scope == "each_column"
    assert "id" in check.by_column
    assert len(check.by_column["id"].metrics) == 2
    assert check.by_column["id"].expect["completeness"].min == 0.99

def test_parameterized_metric():
    config_data = {
        "version": "2",
        "datasets": {"ds": {"source": "s.csv"}},
        "checks": {
            "param_check": {
                "dataset": "ds",
                "metrics": [
                    {"name": "regex_match", "params": {"pattern": "^A"}}
                ]
            }
        }
    }
    config = RootConfigV2(**config_data)
    metric = config.checks["param_check"].metrics[0]
    assert metric.name == "regex_match"
    assert metric.params["pattern"] == "^A"
