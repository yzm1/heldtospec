import pytest

from quivra.config.models import AnalysisTask, RootConfig


def test_new_vocabulary_sources():
    config_dict = {
        "sources": [
            {"name": "test_source", "files": [{"alias": "f1", "path": "data.csv"}]}
        ]
    }
    config = RootConfig(**config_dict)
    assert len(config.data_sources) == 1
    assert config.data_sources[0].name == "test_source"


def test_new_vocabulary_validate():
    config_dict = {
        "validate": [
            {"name": "test_task", "dataset": "test_source", "scope": "each_column"}
        ]
    }
    config = RootConfig(**config_dict)
    assert len(config.analysis_tasks) == 1
    assert config.analysis_tasks[0].name == "test_task"


def test_new_vocabulary_checks():
    config_dict = {
        "validate": [
            {
                "name": "test_task",
                "dataset": "test_source",
                "scope": "each_column",
                "checks": ["row_count"],
            }
        ]
    }
    config = RootConfig(**config_dict)
    task = config.analysis_tasks[0]
    assert len(task.default_metrics) == 1
    assert task.default_metrics[0] == "row_count"


def test_mixed_vocabulary():
    # It should be possible to mix old and new (though not recommended, Pydantic handles it)
    # Actually, Pydantic AliasChoices picks the first one found.
    config_dict = {
        "sources": [
            {"name": "source1", "files": [{"alias": "f1", "path": "data1.csv"}]}
        ],
        "analysis_tasks": [  # Old key
            {
                "name": "task1",
                "dataset": "source1",
                "scope": "each_column",
                "checks": ["row_count"],  # New key inside old key
            }
        ],
    }
    config = RootConfig(**config_dict)
    assert len(config.data_sources) == 1
    assert len(config.analysis_tasks) == 1
    assert config.analysis_tasks[0].default_metrics[0] == "row_count"

def test_columns_shorthand():
    config_dict = {
        "validate": [
            {
                "name": "task1",
                "dataset": "ds1",
                "scope": "each_column",
                "columns": {
                    "col1": ["check1", "check2"],
                    "col2": ["check3"]
                }
            }
        ]
    }
    config = RootConfig(**config_dict)
    task = config.analysis_tasks[0]
    assert len(task.column_metrics) == 2
    # Order is not guaranteed for dict iteration in older python, but 3.7+ preserves insertion order
    # We can check if the rules exist
    rules = task.column_metrics
    col1_rule = next(r for r in rules if "col1" in r.cols)
    assert "check1" in col1_rule.metrics
    assert "check2" in col1_rule.metrics
    
    col2_rule = next(r for r in rules if "col2" in r.cols)
    assert "check3" in col2_rule.metrics

def test_table_shorthand():
    config_dict = {
        "validate": [
            {
                "name": "task1",
                "dataset": "ds1",
                "scope": "each_column",
                "checks": ["null_percentage"],
                "table": ["row_count"]
            }
        ]
    }
    config = RootConfig(**config_dict)
    # Should be expanded into two tasks
    assert len(config.analysis_tasks) == 2
    
    task1 = config.analysis_tasks[0]
    assert task1.name == "task1"
    assert task1.data_view_strategy == "each_column"
    assert "null_percentage" in task1.default_metrics
    
    task2 = config.analysis_tasks[1]
    assert task2.name == "task1_table_checks"
    assert task2.data_view_strategy == "table"
    assert "row_count" in task2.default_metrics
