"""A sampled run must not enter the baseline that full runs are judged against.

`get_baseline_metric` filters on source, metric and column - not on how the run
was executed. With `--store-results`, a `--sample` run was written beside full
ones with nothing to tell them apart, so the series for `row_count` over a
10,005-row file came back as:

    [100.0, 10005.0, 10005.0, 10005.0]

That is not one outlier among four. It inflates the deviation far enough that a
genuine drop stops registering, so a single sampled run silently disables
anomaly detection for that metric - the failure mode that looks like everything
is fine.

Finding 453 made the *result* say it was sampled. This is the same gap one layer
down: history recorded only `project_name` and `environment`, so the fact was
lost on the way into the database even once the result carried it.

The sampled value is still stored. It is excluded from the baseline, not
discarded - the run happened and its record is real; it just cannot serve as
evidence about a dataset it only partly read.
"""

import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
ROWS = 10_005


@pytest.fixture
def dataset(tmp_path):
    import polars as pl

    path = tmp_path / "d.parquet"
    pl.DataFrame({"v": [1.0] * ROWS}).write_parquet(path)
    return path


@pytest.fixture
def config(tmp_path, dataset):
    path = tmp_path / "c.yaml"
    path.write_text(
        f"""sources:
  - name: s
    files: [{{alias: a, path: {dataset}}}]
validate:
  - {{name: t, dataset: s, scope: table, checks: [row_count]}}
""",
        encoding="utf-8",
    )
    return path


def _metric_values(db) -> list[float]:
    """Read through a closed connection - a leaked sqlite handle surfaces later
    as an unraisable-exception warning in whatever test happens to run next,
    which is how this file first failed."""
    with closing(sqlite3.connect(db)) as connection:
        return [
            row[0]
            for row in connection.execute("SELECT metric_value FROM metric_results")
        ]


def _run(config, db, *flags):
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec",
            "-c",
            str(config),
            "--store-results",
            "--db-path",
            str(db),
            *flags,
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert completed.returncode == 0, completed.stdout[-2000:]


@pytest.fixture
def history(tmp_path, config):
    """Three full runs, then one sampled - the order a developer would produce
    by running a quick check against a project that stores its results."""
    db = tmp_path / "history.db"
    for _ in range(3):
        _run(config, db)
    _run(config, db, "--sample", "--sample-size", "100")
    return db


def test_the_setup_really_stored_a_sampled_run(history):
    """Guard on the premise: if the sampled run were not stored, or not sampled,
    every assertion below would be about nothing."""
    assert sorted(_metric_values(history)) == [
        100.0,
        float(ROWS),
        float(ROWS),
        float(ROWS),
    ]


def test_the_stored_run_records_that_it_was_sampled(history):
    with closing(sqlite3.connect(history)) as connection:
        sampled = [
            json.loads(row[0]).get("sampling")
            for row in connection.execute("SELECT metadata FROM runs")
            if row[0]
        ]
    assert sum(1 for entry in sampled if entry) == 1, (
        "history did not record which run was sampled"
    )


def test_the_baseline_excludes_the_sampled_run(history):
    sys.path.insert(0, str(REPO_ROOT / "src"))
    from heldtospec.history.store import ResultStore

    series = ResultStore(str(history)).get_baseline_metric("t", "row_count", limit=10)
    assert series == [float(ROWS)] * 3, (
        f"the sampled run entered the baseline series: {series}"
    )


def test_the_sampled_value_is_kept_not_deleted(history):
    """Excluded from the baseline, still on the record. Dropping it would lose a
    run that genuinely happened."""
    assert 100.0 in _metric_values(history)


def test_rows_predating_the_marker_count_as_full_runs(tmp_path, config):
    """Backward compatibility. A database written before sampling was recorded
    has no marker on any run; those must stay in the baseline rather than
    vanishing from it."""
    sys.path.insert(0, str(REPO_ROOT / "src"))
    from heldtospec.history.store import ResultStore

    db = tmp_path / "old.db"
    _run(config, db)
    with closing(sqlite3.connect(db)) as connection:
        connection.execute("UPDATE runs SET metadata = NULL")
        connection.commit()

    assert ResultStore(str(db)).get_baseline_metric("t", "row_count", limit=10) == [
        float(ROWS)
    ]
