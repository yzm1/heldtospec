"""`heldtospec watch run` could not evaluate any metric at all.

main.py, lineage.py and plugins.py each call `discover_and_load_all_metrics`
before doing anything with a config. `watch.run_detection` called
`run_pipeline` directly and did not, so the registry was empty and every run
died with:

    Execution failed: Metric 'row_count' not found. Available metrics: None
    registered.

The whole anomaly-detection command was inert -- not wrong about a value, but
unable to reach one. It failed identically on data that matched the baseline
and on data far outside it, which is why running both and comparing found it:
a detector that answers the same way to both answers nothing.

The statistics behind it were never the problem. On a twelve-run history of
[99]*4 + [100]*2 + [101]*3 + [102]*3 the learned baseline is mean 100.42,
median 100.50, sample standard deviation 1.24 -- the sample value, not the
population 1.19 -- and the reported range [97.94, 102.90] is exactly two
standard deviations.
"""

import json
import subprocess
import sys

import polars as pl
import pytest

HISTORY_VALUES = [99, 99, 99, 99, 100, 100, 101, 101, 101, 102, 102, 102]

CONFIG = """version: "0.2"
sources:
  - name: main
    files:
      - alias: main
        path: {path}
validate:
  - name: t
    dataset: main
    scope: table
    checks:
      - row_count
"""


def _heldtospec(*args, cwd):
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", *args],
        capture_output=True,
        text=True,
        timeout=600,
        cwd=cwd,
    )


@pytest.fixture
def workspace(tmp_path):
    """A learned baseline, written straight to history rather than run 12 times."""
    history = tmp_path / "history"
    history.mkdir()
    for index, value in enumerate(HISTORY_VALUES):
        record = {
            "task_name": "t",
            "dataset": "main",
            "metric": "row_count",
            "column": None,
            "value": value,
            "scope": "table",
        }
        (history / f"run-{index:02d}.json").write_text(json.dumps([record]))

    config = tmp_path / "c.yaml"
    config.write_text(CONFIG.format(path=tmp_path / "data.csv"))

    learned = _heldtospec("watch", "learn", "--history-dir", str(history), cwd=tmp_path)
    assert learned.returncode == 0, learned.stdout + learned.stderr
    return tmp_path, config


def _write_rows(directory, count):
    pl.DataFrame({"v": range(count)}).write_csv(directory / "data.csv")


def test_a_run_matching_the_baseline_passes(workspace):
    directory, config = workspace
    _write_rows(directory, 100)

    result = _heldtospec("watch", "run", "-c", str(config), cwd=directory)

    assert "not found" not in result.stderr, result.stderr
    assert "None registered" not in result.stderr, result.stderr
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_run_far_outside_the_baseline_is_flagged(workspace):
    """Guard: passing everything would satisfy the test above."""
    directory, config = workspace
    _write_rows(directory, 400)

    result = _heldtospec("watch", "run", "-c", str(config), cwd=directory)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "anomal" in (result.stdout + result.stderr).lower()


def test_the_learned_baseline_uses_the_sample_deviation(workspace):
    """The reported range is mean +/- 2 sample standard deviations."""
    import statistics

    directory, _ = workspace
    result = _heldtospec("watch", "status", cwd=directory)

    mean = statistics.mean(HISTORY_VALUES)
    deviation = statistics.stdev(HISTORY_VALUES)
    assert f"{mean:.2f}" in result.stdout, result.stdout
    assert f"{deviation:.2f}" in result.stdout, result.stdout
    # The population value must not be what is reported.
    assert f"{statistics.pstdev(HISTORY_VALUES):.2f}" != f"{deviation:.2f}"
