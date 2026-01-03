import pytest

from quivra import registry
from quivra.capabilities import ViewCapability
from quivra.config import AnalysisTask
from quivra.errors import ConfigError
from quivra.validator import validate_metric_capabilities


@pytest.fixture(autouse=True)
def clear_registry():
    registry._REGISTRY.clear()
    yield
    registry._REGISTRY.clear()


def test_valid_capability_match():
    @registry.register(capabilities={ViewCapability.ITERATES_OVER_COLUMNS})
    def metric_needs_col(df):
        pass

    task = AnalysisTask(
        name="t",
        data_source_name="ds",
        data_view_strategy="columns",
        default_metrics=["metric_needs_col"],
    )

    # Strategy provides ITERATES_OVER_COLUMNS
    caps = {ViewCapability.ITERATES_OVER_COLUMNS}
    validate_metric_capabilities(task, caps)  # Should not raise


def test_invalid_capability_match():
    @registry.register(capabilities={ViewCapability.PROVIDES_FULL_DATASOURCE})
    def metric_needs_full(df):
        pass

    task = AnalysisTask(
        name="t",
        data_source_name="ds",
        data_view_strategy="columns",
        default_metrics=["metric_needs_full"],
    )

    # Strategy only provides ITERATES_OVER_COLUMNS
    caps = {ViewCapability.ITERATES_OVER_COLUMNS}

    with pytest.raises(ConfigError, match="needs .*PROVIDES_FULL_DATASOURCE"):
        validate_metric_capabilities(task, caps)


def test_no_requirements():
    @registry.register
    def metric_any(df):
        pass

    task = AnalysisTask(
        name="t",
        data_source_name="ds",
        data_view_strategy="columns",
        default_metrics=["metric_any"],
    )

    caps = {ViewCapability.ITERATES_OVER_COLUMNS}
    validate_metric_capabilities(task, caps)  # Should not raise


def test_multiple_requirements_met():
    @registry.register(
        capabilities={
            ViewCapability.ITERATES_OVER_COLUMNS,
            ViewCapability.ACCEPTS_DATASOURCE_GROUPING,
        }
    )
    def metric_complex(df):
        pass

    task = AnalysisTask(
        name="t",
        data_source_name="ds",
        data_view_strategy="columns",
        default_metrics=["metric_complex"],
    )

    caps = {
        ViewCapability.ITERATES_OVER_COLUMNS,
        ViewCapability.ACCEPTS_DATASOURCE_GROUPING,
        ViewCapability.PROVIDES_AGGREGATE_SLICE,
    }
    validate_metric_capabilities(task, caps)  # Should not raise


def test_multiple_requirements_unmet():
    @registry.register(
        capabilities={
            ViewCapability.ITERATES_OVER_COLUMNS,
            ViewCapability.ACCEPTS_DATASOURCE_GROUPING,
        }
    )
    def metric_complex(df):
        pass

    task = AnalysisTask(
        name="t",
        data_source_name="ds",
        data_view_strategy="columns",
        default_metrics=["metric_complex"],
    )

    caps = {ViewCapability.ITERATES_OVER_COLUMNS}  # Missing GROUPING

    with pytest.raises(ConfigError, match="Missing: .*ACCEPTS_DATASOURCE_GROUPING"):
        validate_metric_capabilities(task, caps)


def test_parameterized_metric_validation():
    @registry.register(
        capabilities={ViewCapability.ITERATES_OVER_COLUMNS},
        param_schema={"p": {"type": int, "required": True}},
    )
    def metric_param(df, p):
        pass

    task = AnalysisTask(
        name="t",
        data_source_name="ds",
        data_view_strategy="columns",
        default_metrics=[{"name": "metric_param", "parameters": {"p": 1}}],
    )

    caps = {ViewCapability.ITERATES_OVER_COLUMNS}
    validate_metric_capabilities(task, caps)  # Should not raise

    caps_invalid = {ViewCapability.PROVIDES_FULL_DATASOURCE}
    with pytest.raises(ConfigError, match="needs .*ITERATES_OVER_COLUMNS"):
        validate_metric_capabilities(task, caps_invalid)
