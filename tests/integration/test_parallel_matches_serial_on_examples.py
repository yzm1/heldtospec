"""`--parallel` must compute what serial computes, on every shipped example.

The roadmap claimed this was already true -- "`--parallel` is now swept
against serial across every shipped example". It was not. One synthetic
config was compared, in `test_parallel_matches_serial.py`, which is a real
test of the plumbing (picklable loaders, LazyFrames surviving a process
boundary) but exercises one shape.

The shipped examples are the shapes that matter: joins across formats, custom
metrics and sources, expression checks, parameterised metrics, views, JSONL.
A parallel run that silently drops or reorders a task in any of those is
exactly the defect this claim was supposed to rule out.

Runs are compared on content, not exit code. Two of the examples exit 3 by
design -- they demonstrate a threshold gate firing -- and an exit code alone
would let a run that computed nothing agree with one that computed
everything.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = REPO_ROOT / "examples"

#: Documented in its own header as not runnable on its own: it names an output
#: type registered only when `examples/custom_outputs/run_example.py` imports
#: it. `test_examples_validate.py` asserts that rejection.
NOT_RUNNABLE_STANDALONE = {"ex_custom_outputs.yaml"}


def _examples() -> list[Path]:
    found = sorted(
        path
        for path in EXAMPLES.glob("*.yaml")
        if path.name not in NOT_RUNNABLE_STANDALONE
    )
    assert len(found) >= 10, f"example glob looks wrong: {found}"
    return found


def _run(config: Path, out: Path, *flags: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["SLACK_WEBHOOK_URL"] = "https://hooks.slack.com/services/dummy"
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec.cli.main",
            "-c",
            str(config),
            "--out",
            str(out),
            "--format",
            "json",
            *flags,
        ],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )


def _comparable(path: Path) -> list[tuple]:
    """Metric rows, order-independent.

    Parallel execution is free to finish tasks in any order, so row order is
    not part of the contract. What each metric computed is.
    """
    payload = json.loads(path.read_text())
    rows = payload.get("results", payload) if isinstance(payload, dict) else payload
    return sorted(
        (
            row.get("task_name"),
            row.get("metric"),
            row.get("column"),
            repr(row.get("value")),
        )
        for row in rows
    )


@pytest.mark.parametrize("config", _examples(), ids=lambda p: p.name)
def test_parallel_computes_what_serial_computes(config: Path, tmp_path: Path):
    serial_out = tmp_path / "serial.json"
    parallel_out = tmp_path / "parallel.json"

    serial = _run(config, serial_out)
    parallel = _run(config, parallel_out, "--parallel")

    assert serial.returncode == parallel.returncode, (
        f"{config.name}: serial exited {serial.returncode}, parallel exited "
        f"{parallel.returncode}\n{parallel.stdout[-2000:]}{parallel.stderr[-2000:]}"
    )

    if not serial_out.exists():
        pytest.skip(f"{config.name} wrote no results file to compare")

    serial_rows = _comparable(serial_out)
    assert serial_rows, (
        f"{config.name} produced no metric rows, so agreement proves nothing"
    )
    assert serial_rows == _comparable(parallel_out), (
        f"{config.name}: --parallel computed different results from serial"
    )
