"""`--parallel` must produce the same results as a serial run, not crash.

A dataset with two or more files is loaded through a ProcessPoolExecutor --
`dag._load_frames` passes the executor only when `len(dataset.files) > 1`. The
function it submitted was a closure defined inside `_load_frames`, and a
closure cannot be pickled, so every such run died with

    AttributeError: Can't get local object '_load_frames.<locals>.load_with_alias'

reported as exit 5, UNEXPECTED_ERROR. The same config ran fine serially, and a
single-file dataset ran fine either way, so the crash needed both `--parallel`
and a join to appear. `examples/ex_join_quality.yaml` is one such config.

Found by running every example both ways and comparing, rather than by reading
the parallel path.
"""

import json
import pickle
import subprocess
import sys

import polars as pl

from heldtospec import dag

CONFIG = """version: "0.2"
sources:
  - name: joined
    files:
      - alias: left
        path: {left}
      - alias: right
        path: {right}
    join:
      - left: left.id
        right: right.id
        how: inner
validate:
  - name: t
    dataset: joined
    scope: table
    checks:
      - row_count
"""


def _workspace(tmp_path):
    left = tmp_path / "left.csv"
    left.write_text("id,a\n1,10\n2,20\n3,30\n")
    right = tmp_path / "right.csv"
    right.write_text("id,b\n1,x\n2,y\n3,z\n")
    config = tmp_path / "c.yaml"
    config.write_text(CONFIG.format(left=left, right=right))
    return config


def _run(config, out, *flags):
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec",
            "--config",
            str(config),
            "--format",
            "json",
            "--out",
            str(out),
            *flags,
        ],
        capture_output=True,
        text=True,
        timeout=600,
    )
    return completed


def test_a_multi_file_dataset_survives_parallel(tmp_path):
    config = _workspace(tmp_path)
    out = tmp_path / "parallel.json"

    result = _run(config, out, "--parallel")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Can't get local object" not in result.stderr


def test_parallel_and_serial_agree(tmp_path):
    """Guard: exiting 0 while computing something else would still be wrong."""
    config = _workspace(tmp_path)
    serial_out = tmp_path / "serial.json"
    parallel_out = tmp_path / "parallel.json"

    assert _run(config, serial_out).returncode == 0
    assert _run(config, parallel_out, "--parallel").returncode == 0

    def key(rows):
        return sorted(
            (r.get("task_name"), r.get("metric"), r.get("column"), repr(r.get("value")))
            for r in rows
        )

    serial = json.loads(serial_out.read_text())
    parallel = json.loads(parallel_out.read_text())
    assert serial, "the serial run produced no metrics, so agreement proves nothing"
    assert key(serial) == key(parallel)


def test_the_submitted_loader_is_picklable():
    """The direct form of the defect, without needing a subprocess.

    A closure fails here; a partial over a module-level function does not.
    """
    loader = dag._load_one_with_alias
    assert pickle.loads(pickle.dumps(loader)) is loader


def test_a_lazyframe_survives_the_process_boundary():
    """Guard: hoisting the function is pointless if the result cannot return."""
    frame = pl.LazyFrame({"id": [1, 2]})
    assert pickle.loads(pickle.dumps(frame)).collect().height == 2
