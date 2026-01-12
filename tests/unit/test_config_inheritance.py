from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from quivra.config import DataSourceDefinition, RootConfig
from quivra.config.loader import ConfigLoader


@pytest.fixture
def clean_loader():
    return ConfigLoader()


@pytest.fixture
def mock_path(tmp_path):
    def _create_config(name, content):
        p = tmp_path / name
        p.write_text(content, encoding="utf-8")
        return p

    return _create_config


def test_load_simple_extends(clean_loader, mock_path):
    base = mock_path(
        "base.yaml",
        """
    sources:
      - name: base_source
        files:
          - alias: base
            path: data.csv
    """,
    )
    child = mock_path(
        "child.yaml",
        """
    extends: base.yaml
    sources:
      - name: child_source
        files:
          - alias: child
            path: child.csv
    """,
    )

    cfg = clean_loader.load_configs([child])
    assert len(cfg.data_sources) == 2
    names = {ds.name for ds in cfg.data_sources}
    assert "base_source" in names
    assert "child_source" in names


def test_load_defaults(clean_loader, mock_path):
    common = mock_path(
        "common.yaml",
        """
    sources:
      - name: common_source
        files:
          - alias: common
            path: common.csv
    """,
    )
    main = mock_path(
        "main.yaml",
        """
    defaults:
      - common.yaml
    sources:
      - name: main_source
        files:
            - alias: main
              path: main.csv
    """,
    )

    cfg = clean_loader.load_configs([main])
    assert len(cfg.data_sources) == 2
    names = {ds.name for ds in cfg.data_sources}
    assert "common_source" in names
    assert "main_source" in names


def test_circular_dependency(clean_loader, mock_path):
    # a extends b, b extends a
    a = mock_path("a.yaml", "extends: b.yaml")
    b = mock_path("b.yaml", "extends: a.yaml")

    with pytest.raises(Exception) as exc:
        clean_loader.load_configs([a])
    assert "Circular dependency" in str(exc.value)


def test_override_source(clean_loader, mock_path):
    base = mock_path(
        "base.yaml",
        """
    sources:
      - name: src1
        files:
          - alias: f1
            path: old.csv
    """,
    )
    child = mock_path(
        "child.yaml",
        """
    extends: base.yaml
    sources:
      - name: src1
        files:
          - alias: f1
            path: new.csv
    """,
    )

    cfg = clean_loader.load_configs([child])
    assert len(cfg.data_sources) == 1
    assert cfg.data_sources[0].name == "src1"
    # Access the first file in the files list
    assert cfg.data_sources[0].files[0].path == "new.csv"
