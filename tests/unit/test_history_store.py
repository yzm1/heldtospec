import os
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from heldtospec.history import HistoricalMetricResult, HistoricalRun, ResultStore


@pytest.fixture
def store(tmp_path):
    db_path = tmp_path / "history.db"
    return ResultStore(str(db_path))


def test_init_db(store):
    assert os.path.exists(store.db_path)
    # Check tables
    conn = sqlite3.connect(store.db_path)
    tables = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall()
    table_names = [t[0] for t in tables]
    assert "runs" in table_names
    assert "metric_results" in table_names
    conn.close()


def test_store_connection_is_closed_after_its_context(store):
    with store._get_connection() as conn:
        assert conn.execute("SELECT 1").fetchone()[0] == 1

    with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
        conn.execute("SELECT 1")


def test_save_and_get_run(store):
    run = HistoricalRun(
        run_id="run-1",
        timestamp=datetime.now(timezone.utc),
        status="success",
        metadata={"user": "test"},
    )

    results = [
        HistoricalMetricResult(
            run_id="run-1",
            source_name="source1",
            metric_name="row_count",
            metric_value=100.0,
            metric_value_str="100",
            passed=True,
        )
    ]

    store.save_run(run, results)

    # Retrieve
    fetched = store.get_run("run-1")
    assert fetched is not None
    assert fetched.run_id == "run-1"
    assert fetched.metadata["user"] == "test"


def test_run_timestamps_are_normalized_to_utc():
    naive = HistoricalRun(
        run_id="naive", timestamp=datetime(2025, 1, 1), status="success"
    )
    offset = HistoricalRun(
        run_id="offset",
        timestamp=datetime(2025, 1, 1, 2, tzinfo=timezone(timedelta(hours=2))),
        status="success",
    )

    assert naive.timestamp.isoformat() == "2025-01-01T00:00:00+00:00"
    assert offset.timestamp.isoformat() == "2025-01-01T00:00:00+00:00"


def test_baseline_order_uses_instants_not_offset_spellings(store):
    runs = [
        (
            "older",
            datetime(2025, 1, 1, 0, 30, tzinfo=timezone(timedelta(hours=2))),
            1.0,
        ),
        ("newer", datetime(2025, 1, 1, tzinfo=timezone.utc), 2.0),
    ]
    for run_id, timestamp, value in runs:
        store.save_run(
            HistoricalRun(run_id=run_id, timestamp=timestamp, status="success"),
            [
                HistoricalMetricResult(
                    run_id=run_id,
                    source_name="source",
                    metric_name="metric",
                    metric_value=value,
                )
            ],
        )

    assert store.get_baseline_metric("source", "metric") == [2.0, 1.0]


def test_get_baseline_metric(store):
    # Insert 3 runs
    for i in range(3):
        run_id = f"run-{i}"
        run = HistoricalRun(
            run_id=run_id,
            timestamp=datetime.fromtimestamp(1000 + i * 100),  # different times
            status="success",
        )
        result = HistoricalMetricResult(
            run_id=run_id,
            source_name="source1",
            metric_name="mean_val",
            column_name="col1",
            metric_value=10.0 + i,  # 10.0, 11.0, 12.0
            metric_value_str=str(10.0 + i),
        )
        store.save_run(run, [result])

    # Fetch baseline (limit 2)
    values = store.get_baseline_metric("source1", "mean_val", "col1", limit=2)

    # Should get most recent first (run-2, run-1) -> [12.0, 11.0]
    assert len(values) == 2
    assert values[0] == 12.0
    assert values[1] == 11.0


def test_save_complex_attributes(store):
    run = HistoricalRun(
        run_id="run-complex", timestamp=datetime.now(), status="success"
    )
    result = HistoricalMetricResult(
        run_id="run-complex",
        source_name="source1",
        metric_name="complex",
        attributes={"threshold": {"min": 5}, "tags": ["a", "b"]},
        metric_value=None,
    )
    store.save_run(run, [result])

    with store._get_connection() as conn:
        row = conn.execute("SELECT attributes FROM metric_results").fetchone()
        assert '{"min": 5}' in row[0]
