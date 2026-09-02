import pytest

from heldtospec import registry
from heldtospec.capabilities import ScopeCapability
from heldtospec.config import AnalysisTask
from heldtospec.errors import ConfigError
from heldtospec.validator import validate_metric_capabilities


@pytest.fixture(autouse=True)
def clear_registry():
    saved = registry._REGISTRY.copy()
    registry._REGISTRY.clear()
    yield
    registry._REGISTRY.clear()
    registry._REGISTRY.update(saved)


def test_valid_capability_match():
    @registry.register(capabilities={ScopeCapability.ITERATES_OVER_COLUMNS})
    def metric_needs_col(df):
        pass

    task = AnalysisTask(
        name="t",
        data_source_name="ds",
        scope="columns",
        default_metrics=["metric_needs_col"],
    )

    # Strategy provides ITERATES_OVER_COLUMNS
    caps = {ScopeCapability.ITERATES_OVER_COLUMNS}
    validate_metric_capabilities(task, caps)  # Should not raise


def test_invalid_capability_match():
    @registry.register(capabilities={ScopeCapability.PROVIDES_FULL_DATASOURCE})
    def metric_needs_full(df):
        pass

    task = AnalysisTask(
        name="t",
        data_source_name="ds",
        scope="columns",
        default_metrics=["metric_needs_full"],
    )

    # Strategy only provides ITERATES_OVER_COLUMNS
    caps = {ScopeCapability.ITERATES_OVER_COLUMNS}

    with pytest.raises(ConfigError, match="needs .*PROVIDES_FULL_DATASOURCE"):
        validate_metric_capabilities(task, caps)


def test_no_requirements():
    @registry.register
    def metric_any(df):
        pass

    task = AnalysisTask(
        name="t",
        data_source_name="ds",
        scope="columns",
        default_metrics=["metric_any"],
    )

    caps = {ScopeCapability.ITERATES_OVER_COLUMNS}
    validate_metric_capabilities(task, caps)  # Should not raise


def test_multiple_requirements_met():
    @registry.register(
        capabilities={
            ScopeCapability.ITERATES_OVER_COLUMNS,
            ScopeCapability.ACCEPTS_DATASOURCE_GROUPING,
        }
    )
    def metric_complex(df):
        pass

    task = AnalysisTask(
        name="t",
        data_source_name="ds",
        scope="columns",
        default_metrics=["metric_complex"],
    )

    caps = {
        ScopeCapability.ITERATES_OVER_COLUMNS,
        ScopeCapability.ACCEPTS_DATASOURCE_GROUPING,
        ScopeCapability.PROVIDES_AGGREGATE_SLICE,
    }
    validate_metric_capabilities(task, caps)  # Should not raise


def test_multiple_requirements_unmet():
    @registry.register(
        capabilities={
            ScopeCapability.ITERATES_OVER_COLUMNS,
            ScopeCapability.ACCEPTS_DATASOURCE_GROUPING,
        }
    )
    def metric_complex(df):
        pass

    task = AnalysisTask(
        name="t",
        data_source_name="ds",
        scope="columns",
        default_metrics=["metric_complex"],
    )

    caps = {ScopeCapability.ITERATES_OVER_COLUMNS}  # Missing GROUPING

    with pytest.raises(ConfigError, match="Missing: .*ACCEPTS_DATASOURCE_GROUPING"):
        validate_metric_capabilities(task, caps)


def test_parameterized_metric_validation():
    @registry.register(
        capabilities={ScopeCapability.ITERATES_OVER_COLUMNS},
        parameters={"p": {"type": int, "required": True}},
    )
    def metric_param(df, p):
        pass

    task = AnalysisTask(
        name="t",
        data_source_name="ds",
        scope="columns",
        default_metrics=[{"name": "metric_param", "parameters": {"p": 1}}],
    )

    caps = {ScopeCapability.ITERATES_OVER_COLUMNS}
    validate_metric_capabilities(task, caps)  # Should not raise

    caps_invalid = {ScopeCapability.PROVIDES_FULL_DATASOURCE}
    with pytest.raises(ConfigError, match="needs .*ITERATES_OVER_COLUMNS"):
        validate_metric_capabilities(task, caps_invalid)
