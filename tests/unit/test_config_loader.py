# tests/unit/test_config_loader.py

import os
from pathlib import Path

import pytest

from quivra.config import RootConfig
from quivra.config.loader import ConfigLoader
from quivra.errors import ConfigError


def test_load_single_config(tmp_path):
    config_file = tmp_path / "config.yaml"
    config_file.write_text("""
datasets:
  - name: ds1
    files:
      - alias: f1
        path: data.csv
estimators:
  - name: task1
    dataset: ds1
    view: columns
    """)

    loader = ConfigLoader()
    cfg = loader.load_configs([config_file])

    assert len(cfg.data_sources) == 1
    assert cfg.data_sources[0].name == "ds1"
    assert len(cfg.analysis_tasks) == 1
    assert cfg.analysis_tasks[0].name == "task1"


def test_load_multiple_configs_merge(tmp_path):
    cfg1 = tmp_path / "cfg1.yaml"
    cfg1.write_text("""
datasets:
  - name: ds1
    files:
      - alias: f1
        path: data1.csv
estimators:
  - name: task1
    dataset: ds1
    view: columns
    """)

    cfg2 = tmp_path / "cfg2.yaml"
    cfg2.write_text("""
datasets:
  - name: ds2
    files:
      - alias: f2
        path: data2.csv
estimators:
  - name: task2
    dataset: ds2
    view: columns
    """)

    loader = ConfigLoader()
    cfg = loader.load_configs([cfg1, cfg2])

    assert len(cfg.data_sources) == 2
    names = {ds.name for ds in cfg.data_sources}
    assert names == {"ds1", "ds2"}

    assert len(cfg.analysis_tasks) == 2
    task_names = {t.name for t in cfg.analysis_tasks}
    assert task_names == {"task1", "task2"}


def test_merge_override_datasource(tmp_path):
    cfg1 = tmp_path / "cfg1.yaml"
    cfg1.write_text("""
datasets:
  - name: ds1
    files:
      - alias: f1
        path: original.csv
    """)

    cfg2 = tmp_path / "cfg2.yaml"
    cfg2.write_text("""
datasets:
  - name: ds1
    files:
      - alias: f1
        path: overridden.csv
    """)

    loader = ConfigLoader()
    cfg = loader.load_configs([cfg1, cfg2])

    assert len(cfg.data_sources) == 1
    assert cfg.data_sources[0].name == "ds1"
    assert cfg.data_sources[0].files[0].path == "overridden.csv"


def test_env_var_substitution(tmp_path, monkeypatch):
    monkeypatch.setenv("MY_PATH", "env_data.csv")

    config_file = tmp_path / "config.yaml"
    config_file.write_text("""
datasets:
  - name: ds1
    files:
      - alias: f1
        path: ${MY_PATH}
    """)

    loader = ConfigLoader()
    cfg = loader.load_configs([config_file])

    assert cfg.data_sources[0].files[0].path == "env_data.csv"


def test_missing_env_var_error(tmp_path):
    config_file = tmp_path / "config.yaml"
    config_file.write_text("""
datasets:
  - name: ds1
    files:
      - alias: f1
        path: ${MISSING_VAR}
    """)

    loader = ConfigLoader()
    with pytest.raises(ConfigError, match="Missing configuration: MISSING_VAR"):
        loader.load_configs([config_file])


def test_missing_file_error(tmp_path):
    loader = ConfigLoader()
    with pytest.raises(ConfigError, match="Config file not found"):
        loader.load_configs([tmp_path / "nonexistent.yaml"])


def test_empty_file_warning(tmp_path, caplog):
    empty_file = tmp_path / "empty.yaml"
    empty_file.touch()

    loader = ConfigLoader()
    cfg = loader.load_configs([empty_file])

    assert "is empty" in caplog.text
    assert len(cfg.data_sources) == 0


def test_invalid_yaml_error(tmp_path):
    bad_file = tmp_path / "bad.yaml"
    bad_file.write_text("datasets: [ unclosed list")

    loader = ConfigLoader()
    with pytest.raises(ConfigError, match="Error loading/validating"):
        loader.load_configs([bad_file])


def test_includes_composition(tmp_path):
    """Test the 'includes' field for config composition."""
    # Create partial config files
    sources_cfg = tmp_path / "sources.yaml"
    sources_cfg.write_text("""
datasets:
  - name: ds1
    files:
      - alias: f1
        path: data1.csv
    """)

    tasks_cfg = tmp_path / "tasks.yaml"
    tasks_cfg.write_text("""
estimators:
  - name: task1
    dataset: ds1
    view: columns
    """)

    # Create main config that includes both
    main_cfg = tmp_path / "main.yaml"
    main_cfg.write_text("""
includes:
  - sources.yaml
  - tasks.yaml
    """)

    loader = ConfigLoader()
    cfg = loader.load_configs([main_cfg])

    assert len(cfg.data_sources) == 1
    assert cfg.data_sources[0].name == "ds1"
    assert len(cfg.analysis_tasks) == 1
    assert cfg.analysis_tasks[0].name == "task1"


def test_includes_with_extends(tmp_path):
    """Test combining 'includes' and 'extends'."""
    # Base config
    base_cfg = tmp_path / "base.yaml"
    base_cfg.write_text("""
datasets:
  - name: base_ds
    files:
      - alias: base
        path: base.csv
    """)

    # Partial config
    extra_cfg = tmp_path / "extra.yaml"
    extra_cfg.write_text("""
datasets:
  - name: extra_ds
    files:
      - alias: extra
        path: extra.csv
    """)

    # Main config extends base and includes extra
    main_cfg = tmp_path / "main.yaml"
    main_cfg.write_text("""
extends: base.yaml
includes:
  - extra.yaml
    """)

    loader = ConfigLoader()
    cfg = loader.load_configs([main_cfg])

    assert len(cfg.data_sources) == 2
    names = {ds.name for ds in cfg.data_sources}
    assert names == {"base_ds", "extra_ds"}


def test_includes_override_order(tmp_path):
    """Test that later includes override earlier ones."""
    inc1 = tmp_path / "inc1.yaml"
    inc1.write_text("""
datasets:
  - name: ds1
    files:
      - alias: f1
        path: first.csv
    """)

    inc2 = tmp_path / "inc2.yaml"
    inc2.write_text("""
datasets:
  - name: ds1
    files:
      - alias: f1
        path: second.csv
    """)

    main_cfg = tmp_path / "main.yaml"
    main_cfg.write_text("""
includes:
  - inc1.yaml
  - inc2.yaml
    """)

    loader = ConfigLoader()
    cfg = loader.load_configs([main_cfg])

    assert len(cfg.data_sources) == 1
    assert cfg.data_sources[0].files[0].path == "second.csv"


def test_defaults_still_works(tmp_path):
    """Test that legacy 'defaults' field still works for backward compatibility."""
    default_cfg = tmp_path / "default.yaml"
    default_cfg.write_text("""
datasets:
  - name: default_ds
    files:
      - alias: def
        path: default.csv
    """)

    main_cfg = tmp_path / "main.yaml"
    main_cfg.write_text("""
defaults:
  - default.yaml
    """)

    loader = ConfigLoader()
    cfg = loader.load_configs([main_cfg])

    assert len(cfg.data_sources) == 1
    assert cfg.data_sources[0].name == "default_ds"
