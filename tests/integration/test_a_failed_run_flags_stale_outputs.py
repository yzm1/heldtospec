"""A run that dies before writing its outputs leaves the previous run's in place.

Verified: a passing run writes `stale.json` with `passed: true`; the next run
fails to load its only data source and exits 2; `stale.json` still says
`passed: true`, with the *earlier* run's `run_id`. The junit report behaves the
same way, and that is the worse half - CI publishes junit, so the test report
shows the previous green suite.

The failure escapes as a `HeldToSpecError` and is caught at the top of the CLI,
which is before `execute_result_actions` ever runs. The `--degradation-mode
allow_partial` path does not have this problem: it produces a result carrying an
error record, so the outputs are written and describe the run that just
happened.

Why a warning and not something stronger. A warning is a weak fix in general and
findings 443 and 453 are about exactly how weak - nobody reads the log of a
*passing* build. This is the opposite case: the run has already failed loudly
with a CRITICAL line and a non-zero exit, so whoever is reading anything is
reading this. Deleting the files would destroy an artefact the user may still
want, and rerouting the failure through the normal result path so outputs run is
a change to error flow far beyond what this defect justifies.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def good_data(tmp_path):
    import polars as pl

    path = tmp_path / "g.parquet"
    pl.DataFrame({"v": [1.0, 2.0, 3.0]}).write_parquet(path)
    return path


def _config(tmp_path, name, data_path, output):
    path = tmp_path / f"{name}.yaml"
    path.write_text(
        f"""sources:
  - name: s
    files: [{{alias: a, path: {data_path}}}]
validate:
  - {{name: t, dataset: s, scope: table, checks: [row_count]}}
outputs:
  - {{type: json, path: {output}}}
""",
        encoding="utf-8",
    )
    return path


def _run(config):
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", str(config)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )


def test_the_stale_file_really_does_survive(tmp_path, good_data):
    """The premise. If a failing run cleaned up after itself there would be
    nothing to warn about, and the warning below would be noise."""
    output = tmp_path / "out.json"
    assert _run(_config(tmp_path, "ok", good_data, output)).returncode == 0
    first = json.loads(output.read_text(encoding="utf-8"))
    assert first["passed"] is True

    failing = _run(_config(tmp_path, "bad", tmp_path / "absent.parquet", output))
    assert failing.returncode == 2
    second = json.loads(output.read_text(encoding="utf-8"))
    assert second["metadata"]["run_id"] == first["metadata"]["run_id"], (
        "the file changed, so this test is no longer describing the defect"
    )


def test_the_failing_run_names_the_stale_file(tmp_path, good_data):
    output = tmp_path / "out.json"
    _run(_config(tmp_path, "ok", good_data, output))
    failing = _run(_config(tmp_path, "bad", tmp_path / "absent.parquet", output))

    combined = failing.stdout + failing.stderr
    assert "left over from an earlier run" in combined
    assert str(output) in combined or output.name in combined


def test_no_warning_when_there_is_nothing_stale(tmp_path):
    """A warning that always fires teaches people to ignore it."""
    output = tmp_path / "never_written.json"
    failing = _run(_config(tmp_path, "bad", tmp_path / "absent.parquet", output))

    assert failing.returncode == 2
    assert not output.exists()
    assert "left over from an earlier run" not in failing.stdout + failing.stderr


def test_a_successful_run_says_nothing_about_staleness(tmp_path, good_data):
    output = tmp_path / "out.json"
    first = _run(_config(tmp_path, "ok", good_data, output))
    second = _run(_config(tmp_path, "ok2", good_data, output))

    assert second.returncode == 0
    assert "left over from an earlier run" not in second.stdout + second.stderr
    assert first.returncode == 0
