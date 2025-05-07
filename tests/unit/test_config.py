# tests/unit/test_config.py
import pytest
from pydantic import ValidationError

# FIXED: Import RootConfig from correct path relative to tests
# Assuming tests/ is sibling to src/
from quivra.config import Dataset, Estimator, FileSpec, JoinRule, RootConfig
from quivra.errors import ConfigError


# --- Estimator Validation ---
def test_estimator_valid_views():
    Estimator(name="e1", dataset="d1", view="vertical-multi")
    Estimator(
        name="e2", dataset="d1", view="vertical-iter", id_col="id", order_col="ts"
    )
    Estimator(name="e3", dataset="d1", view="horizontal", column_range="a,z")
    Estimator(name="e4", dataset="d1", view="impact", predictors=["p1"], targets=["t1"])


def test_estimator_invalid_vertical_iter():
    with pytest.raises(ConfigError, match="id_col is required"):
        Estimator(name="e", dataset="d", view="vertical-iter", order_col="ts")
    with pytest.raises(ConfigError, match="order_col is required"):
        Estimator(name="e", dataset="d", view="vertical-iter", id_col="id")


def test_estimator_invalid_horizontal():
    with pytest.raises(ConfigError, match="column_range is required"):
        Estimator(name="e", dataset="d", view="horizontal")


def test_estimator_invalid_impact():
    with pytest.raises(ConfigError, match="predictors list cannot be empty"):
        Estimator(name="e", dataset="d", view="impact", targets=["t"])
    with pytest.raises(ConfigError, match="targets list cannot be empty"):
        Estimator(name="e", dataset="d", view="impact", predictors=["p"])


# --- FileSpec Nested Data ---
def test_filespec_nested_data():
    fs = FileSpec(
        alias="f",
        path="p.json",
        data_path="results.items",
        json_columns_to_normalize=["details"],
    )
    assert fs.data_path == "results.items"
    assert fs.json_columns_to_normalize == ["details"]


# --- RootConfig Merge ---
def test_rootconfig_merge():
    c1 = RootConfig(
        datasets=[Dataset(name="d1", files=[FileSpec(alias="f1", path="p1")])],
        estimators=[Estimator(name="e1", dataset="d1", view="vertical-multi")],
    )
    c2 = RootConfig(
        datasets=[
            Dataset(name="d1", files=[FileSpec(alias="f2", path="p2")]),
            Dataset(name="d2", files=[]),
        ],
        estimators=[Estimator(name="e2", dataset="d2", view="vertical-multi")],
    )
    # FIXED: Pass *configs to merge method correctly
    merged = RootConfig.merge(c1, c2)
    assert len(merged.datasets) == 2
    assert merged.datasets[0].name == "d1"
    assert merged.datasets[0].files[0].alias == "f2"
    assert merged.datasets[1].name == "d2"
    assert len(merged.estimators) == 2
    assert merged.estimators[0].name == "e1"
    assert merged.estimators[1].name == "e2"


def test_rootconfig_merge_empty_none():
    c1 = RootConfig(datasets=[Dataset(name="d1", files=[])])
    c_empty = RootConfig()
    # FIXED: Pass *configs to merge method correctly
    assert RootConfig.merge(c1, c_empty).datasets[0].name == "d1"
    assert RootConfig.merge(c_empty, c1).datasets[0].name == "d1"
    assert RootConfig.merge(c1, None, c_empty).datasets[0].name == "d1"  # type: ignore # Ignore None type error for test
    assert RootConfig.merge(None, None) == RootConfig()  # type: ignore # Ignore None type error for test
