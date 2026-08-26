import json
import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from .models import HistoricalMetricResult, HistoricalRun

logger = logging.getLogger(__name__)


class ResultStore:
    """
    SQLite-based store for validation results.
    """

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_db()

    @contextmanager
    def _get_connection(self) -> Iterator[sqlite3.Connection]:
        """Yield a transactional connection and always close it afterwards."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        """Initialize the database schema."""
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

        with self._get_connection() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY,
                    timestamp DATETIME,
                    config_hash TEXT,
                    metadata TEXT,
                    status TEXT,
                    duration_ms INTEGER
                )
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS metric_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT,
                    source_name TEXT,
                    metric_name TEXT,
                    column_name TEXT,
                    metric_value REAL,
                    metric_value_str TEXT,
                    attributes TEXT,
                    passed BOOLEAN,
                    FOREIGN KEY(run_id) REFERENCES runs(run_id)
                )
            """)

            # Index for faster lookup of specific metrics
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_metric_lookup
                ON metric_results(source_name, metric_name, column_name, run_id)
            """)

    def save_run(
        self, run: HistoricalRun, results: list[HistoricalMetricResult]
    ) -> None:
        """Save a run and its results to the database."""
        try:
            with self._get_connection() as conn:
                # Save run
                conn.execute(
                    """
                    INSERT INTO runs (run_id, timestamp, config_hash, metadata, status, duration_ms)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        run.run_id,
                        run.timestamp.isoformat(),
                        run.config_hash,
                        json.dumps(run.metadata),
                        run.status,
                        run.duration_ms,
                    ),
                )

                # Save results
                # Prepare batch
                data = [
                    (
                        r.run_id,
                        r.source_name,
                        r.metric_name,
                        r.column_name,
                        r.metric_value,
                        r.metric_value_str,
                        json.dumps(r.attributes),
                        r.passed,
                    )
                    for r in results
                ]

                conn.executemany(
                    """
                    INSERT INTO metric_results (
                        run_id, source_name, metric_name, column_name,
                        metric_value, metric_value_str, attributes, passed
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    data,
                )
            logger.debug(
                f"Saved run {run.run_id} with {len(results)} results to history."
            )

        except Exception as e:
            logger.error(f"Failed to save run to history: {e}")
            raise

    def get_run(self, run_id: str) -> HistoricalRun | None:
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM runs WHERE run_id = ?", (run_id,)
            ).fetchone()
            if not row:
                return None

            return HistoricalRun(
                run_id=row["run_id"],
                timestamp=datetime.fromisoformat(row["timestamp"]),
                config_hash=row["config_hash"],
                metadata=json.loads(row["metadata"]) if row["metadata"] else {},
                status=row["status"],
                duration_ms=row["duration_ms"],
            )

    def get_baseline_metric(
        self,
        source_name: str,
        metric_name: str,
        column_name: str | None = None,
        limit: int = 5,
    ) -> list[float]:
        """
        Get recent numeric values for a specific metric to calculate a baseline.
        Returns list of floats (most recent first).
        """
        # Sampled runs are excluded. This query filters on source, metric and
        # column but not on how the run was executed, so a `--sample` run stored
        # alongside full ones joined the same series: `row_count` came back as
        # [100.0, 10005.0, 10005.0, 10005.0]. That is not one outlier among
        # four - it inflates the deviation far enough that a genuine drop stops
        # registering, so a single sampled run silently disables anomaly
        # detection for that metric.
        #
        # Matched on the stored run metadata. Rows written before that was
        # recorded have no `sampling` key and are treated as full runs, which is
        # right: there was no way to sample them unnoticed *and* record it, and
        # unsampled is what they overwhelmingly are.
        query = """
            SELECT metric_value
            FROM metric_results mr
            JOIN runs r ON mr.run_id = r.run_id
            WHERE mr.source_name = ?
              AND mr.metric_name = ?
              AND mr.metric_value IS NOT NULL
              AND (r.metadata IS NULL OR json_extract(r.metadata, '$.sampling') IS NULL)
        """
        params: list[str | int] = [source_name, metric_name]

        if column_name:
            query += " AND mr.column_name = ?"
            params.append(column_name)
        else:
            query += " AND mr.column_name IS NULL"

        # Sort by timestamp desc
        query += " ORDER BY r.timestamp DESC LIMIT ?"
        params.append(limit)

        with self._get_connection() as conn:
            rows = conn.execute(query, params).fetchall()
            return [row[0] for row in rows]
