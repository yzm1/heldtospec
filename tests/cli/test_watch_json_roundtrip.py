"""HeldToSpec's JSON output must feed its anomaly-baseline learner directly."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

from heldtospec.anomaly.baseline import BaselineStore
from heldtospec.cli.watch import learn_baselines
from heldtospec.errors import ExitCode


def test_cli_json_round_trips_into_watch_learn(tmp_path, monkeypatch):
    data_path = tmp_path / "data.csv"
    data_path.write_text("id,value\n1,10\n2,20\n", encoding="utf-8")
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        """\
sources:
  - name: observations
    files:
      - alias: main
        path: data.csv
validate:
  - name: volume
    dataset: observations
    scope: table
    checks: [row_count]
""",
        encoding="utf-8",
    )
    history_dir = tmp_path / "history"
    history_dir.mkdir()

    run_env = os.environ.copy()
    run_env["NO_COLOR"] = "1"
    for index in range(2):
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "heldtospec",
                "-c",
                str(config_path),
                "--format",
                "json",
                "--out",
                str(history_dir / f"run-{index}.json"),
            ],
            cwd=tmp_path,
            env=run_env,
            check=False,
            capture_output=True,
            text=True,
        )
        assert completed.returncode == 0, completed.stderr

    rows = json.loads((history_dir / "run-0.json").read_text(encoding="utf-8"))
    assert rows[0]["dataset"] == "observations"

    store = BaselineStore(storage_path=str(tmp_path / "baselines"))
    import heldtospec.cli.watch as watch_module

    monkeypatch.setattr(watch_module, "BaselineStore", lambda: store)
    result = learn_baselines(
        argparse.Namespace(history_dir=str(history_dir), min_samples=2)
    )

    assert result == ExitCode.SUCCESS
    baselines = store.list_baselines(dataset="observations")
    assert len(baselines) == 1
    assert baselines[0].identity.check_name == "volume"
    assert baselines[0].identity.metric_name == "row_count"
    assert baselines[0].stats.sample_count == 2
