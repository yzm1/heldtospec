"""The CLI process pool must be safe after Polars initialization."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def _run(config: Path, *options: str) -> list[dict]:
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec",
            "-c",
            str(config),
            "--format",
            "json",
            *options,
        ],
        check=False,
        capture_output=True,
        text=True,
        # 300s matches the convention used by 71 other subprocess calls
        # here. It is a hang guard, not an oracle: the assertion is that
        # parallel and sequential agree, and the clock says nothing about
        # that. 30s was a 2.3x margin over a 13s run, which `-n auto`
        # spends -- this test failed a full-suite run on TimeoutExpired
        # and passed alone. A real hang is unbounded and still trips 300.
        timeout=300,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    return json.loads(completed.stdout)


def _stable_rows(rows: list[dict]) -> list[dict]:
    return [
        {key: value for key, value in row.items() if key != "duration_ms"}
        for row in rows
    ]


def test_parallel_process_pool_matches_sequential_results(tmp_path: Path) -> None:
    data = tmp_path / "events.csv"
    data.write_text(
        "group,sequence,value\na,1,1\na,2,3\nb,1,10\nb,2,14\n",
        encoding="utf-8",
    )
    config = tmp_path / "heldtospec.yaml"
    config.write_text(
        f"""
sources:
  - name: events
    files:
      - alias: events
        path: {data}
validate:
  - name: grouped_means
    dataset: events
    scope: per_group
    scope_options:
      group_by: group
      order_by: sequence
    column_metrics:
      - cols: [value]
        metrics: [column_mean]
""".lstrip(),
        encoding="utf-8",
    )

    sequential = _run(config)
    parallel = _run(config, "--parallel", "--workers", "2")

    assert _stable_rows(parallel) == _stable_rows(sequential)
    assert [row["value"] for row in parallel] == [2.0, 12.0]
