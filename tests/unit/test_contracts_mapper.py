import pytest

from quivra.contracts.mapper import contract_to_checks, parse_duration
from quivra.contracts.models import (
    ColumnDefinition,
    ContractDefinition,
    FreshnessSLA,
    SchemaDefinition,
    SLADefinition,
)


def test_parse_duration():
    assert parse_duration("30s") == 30.0
    assert parse_duration("1m") == 60.0
    assert parse_duration("1h") == 3600.0
    assert parse_duration("1d") == 86400.0
    assert parse_duration("100") == 100.0

    with pytest.raises(ValueError):
        parse_duration("invalid")


def test_contract_to_checks_schema():
    contract = ContractDefinition(
        name="test",
        version="1.0",
        schema=SchemaDefinition(
            columns=[
                ColumnDefinition(name="id", type="Int64", nullable=False, unique=True),
                ColumnDefinition(
                    name="status", type="String", allowed_values=["active", "inactive"]
                ),
            ]
        ),
    )

    checks = contract_to_checks(contract, "my_dataset")

    assert len(checks) == 3

    # Nullable check
    c1 = checks[0]
    assert c1.dataset == "my_dataset"
    assert c1.metric.name == "column_null_percentage"
    assert c1.metric.params["column"] == "id"
    assert c1.expect.eq == 0.0

    # Unique check
    c2 = checks[1]
    assert c2.metric.name == "column_uniqueness_percentage"
    assert c2.metric.params["column"] == "id"
    assert c2.expect.eq == 100.0

    # Allowed values check
    c3 = checks[2]
    assert c3.metric.name == "allowed_values"
    assert c3.metric.params["column"] == "status"
    assert c3.metric.params["allowed_values"] == ["active", "inactive"]


def test_contract_to_checks_sla():
    contract = ContractDefinition(
        name="test",
        version="1.0",
        schema=SchemaDefinition(columns=[]),
        sla=SLADefinition(freshness=FreshnessSLA(max_age="24h", timestamp_column="ts")),
    )

    checks = contract_to_checks(contract, "my_dataset")

    assert len(checks) == 1
    c = checks[0]
    assert c.metric.name == "freshness_check"
    assert c.metric.params["timestamp_col"] == "ts"
    assert c.metric.params["max_age_seconds"] == 86400.0


# --- Regression tests for the checks_to_v1_config AttributeError ---
# checks_to_v1_config referenced `check.metrics`, a field that has never existed
# on CheckDefinition (its field is the singular `metric`), so it raised
# AttributeError for every contract producing a check - i.e. `quivra contract
# verify` was unusable. The tests in tests/cli/test_contract_verify.py @patch
# this function out entirely, so they passed regardless.

from pathlib import Path  # noqa: E402

from quivra.contracts.mapper import (  # noqa: E402
    CheckDefinition,
    ParameterizedMetric,
    checks_to_v1_config,
)


def test_single_string_metric():
    check = CheckDefinition(dataset="d", scope="each_column", metric="row_count")
    cfg = checks_to_v1_config([check], Path("data.csv"))

    assert len(cfg.analysis_tasks) == 1
    assert len(cfg.data_sources) == 1
    # The metric must actually reach the task. `metrics=` was silently dropped
    # by pydantic (the field is `default_metrics`), so tasks were built empty
    # and `contract verify` checked nothing while reporting success.
    assert cfg.analysis_tasks[0].default_metrics == ["row_count"]


def test_parameterized_metric():
    check = CheckDefinition(
        dataset="d",
        scope="each_column",
        metric=ParameterizedMetric(name="column_percentile", params={"percentile": 95}),
    )
    cfg = checks_to_v1_config([check], Path("data.csv"))

    assert len(cfg.analysis_tasks) == 1
    metrics = cfg.analysis_tasks[0].default_metrics
    assert len(metrics) == 1, "parameterized metric must reach the task"
    assert metrics[0].name == "column_percentile"


def test_multiple_checks_all_translate():
    checks = [
        CheckDefinition(dataset="d", scope="each_column", metric="row_count"),
        CheckDefinition(
            dataset="d", scope="each_column", metric="column_null_percentage"
        ),
    ]
    cfg = checks_to_v1_config(checks, Path("data.csv"))

    assert len(cfg.analysis_tasks) >= 1
    all_metrics = [m for t in cfg.analysis_tasks for m in t.default_metrics]
    assert "row_count" in all_metrics
    assert "column_null_percentage" in all_metrics


def test_empty_check_list_is_safe():
    cfg = checks_to_v1_config([], Path("data.csv"))
    assert cfg is not None
