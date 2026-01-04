# tests/unit/test_config_migrate.py

from quivra.config.models import (
    AnalysisTask,
    DataSourceDefinition,
    FileSource,
    RootConfig,
    ThresholdRule,
)
from quivra.config.v2.migrate import migrate_v1_to_v2


def test_migrate_simple_config():
    v1 = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="orders", files=[FileSource(alias="o", path="orders.csv")]
            )
        ],
        analysis_tasks=[
            AnalysisTask(
                name="check_rows",
                dataset="orders",
                scope="table",
                checks=["row_count"],
                thresholds={"row_count": ThresholdRule(min=100)},
            )
        ],
    )

    v2 = migrate_v1_to_v2(v1)

    assert v2.version == "2"
    assert "orders" in v2.datasets
    assert v2.datasets["orders"].source == "orders.csv"

    assert "check_rows" in v2.checks
    check = v2.checks["check_rows"]
    assert check.dataset == "orders"
    assert check.scope == "table"
    assert check.metrics == ["row_count"]
    assert check.expect["row_count"].min == 100


def test_migrate_column_metrics():
    v1 = RootConfig(
        data_sources=[],
        analysis_tasks=[
            AnalysisTask(
                name="col_check",
                dataset="ds",
                scope="columns",
                columns={"id": ["completeness"]},
            )
        ],
    )

    v2 = migrate_v1_to_v2(v1)
    check = v2.checks["col_check"]
    assert check.scope == "each_column"
    assert "id" in check.by_column
    assert check.by_column["id"].metrics == ["completeness"]
