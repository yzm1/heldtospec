"""The exit-code table in docs/CLI.md, checked against the real CLI.

A CLI's exit codes are its machine-readable API: CI pipelines branch on them,
and a code that is documented but unreachable, or reachable but different from
what is written down, breaks a gate silently.

Every code below was produced from a real process before being written here.
Two are not covered and the reasons are recorded rather than left as gaps:

  5  UNEXPECTED_ERROR  the catch-all for a bug in HeldToSpec. Reaching it on
                       purpose would mean injecting a fault into the pipeline,
                       which tests the injection rather than the contract.
  7  PLUGIN_ERROR      needs a broken plugin *installed* in the environment.
                       Verified by hand -- installing a distribution whose
                       `heldtospec.metrics` entry point raises on import exits 7 --
                       but installing one inside the suite would change metric
                       discovery for every other test in the process.
"""

from __future__ import annotations

import pathlib
import re
import subprocess
import sys
import textwrap

import pytest

from heldtospec import ExitCode
from tests.conftest import isolated_env

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def _run(config: pathlib.Path, *extra: str) -> int:
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", str(config), *extra],
        capture_output=True,
        text=True,
        cwd=config.parent,
        env=isolated_env(HELDTOSPEC_LOG_LEVEL="CRITICAL"),
        timeout=300,
    ).returncode


@pytest.fixture
def workspace(tmp_path):
    (tmp_path / "d.csv").write_text("a\n1\n2\n")
    return tmp_path


def _write(workspace, name: str, body: str) -> pathlib.Path:
    path = workspace / name
    path.write_text(textwrap.dedent(body))
    return path


def test_success_is_zero(workspace):
    config = _write(
        workspace,
        "ok.yaml",
        """
        sources: [{name: s, files: [{alias: m, path: d.csv}]}]
        validate: [{name: t, dataset: s, scope: table, checks: [row_count]}]
        """,
    )
    assert _run(config) == ExitCode.SUCCESS


def test_a_malformed_config_is_one(workspace):
    config = _write(
        workspace,
        "bad.yaml",
        """
        sources: [{name: s, files: [{alias: m, path: d.csv}]}]
        nonsense_key: 1
        validate: [{name: t, dataset: s, scope: table, checks: [row_count]}]
        """,
    )
    assert _run(config) == ExitCode.CONFIG_ERROR


def test_a_missing_data_file_is_two(workspace):
    config = _write(
        workspace,
        "missing.yaml",
        """
        sources: [{name: s, files: [{alias: m, path: absent.csv}]}]
        validate: [{name: t, dataset: s, scope: table, checks: [row_count]}]
        """,
    )
    assert _run(config) == ExitCode.DATA_ERROR


def test_an_unparseable_argument_is_also_two(workspace):
    """Documented explicitly in CLI.md, because argparse's own default is 2 and
    that collides with DATA_ERROR."""
    completed = subprocess.run(
        [sys.executable, "-m", "heldtospec", "--no-such-flag"],
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert completed.returncode == ExitCode.DATA_ERROR


def test_a_breached_threshold_is_three(workspace):
    config = _write(
        workspace,
        "thresh.yaml",
        """
        sources: [{name: s, files: [{alias: m, path: d.csv}]}]
        validate:
          - name: t
            dataset: s
            scope: table
            checks: [row_count]
            thresholds: {row_count: {min: 999}}
        """,
    )
    assert _run(config) == ExitCode.THRESHOLD_VIOLATION


def test_degradation_with_one_broken_source_is_six(workspace):
    config = _write(
        workspace,
        "partial.yaml",
        """
        degradation:
          continue_on_error: true
        sources:
          - {name: good, files: [{alias: a, path: d.csv}]}
          - {name: bad, files: [{alias: b, path: absent.csv}]}
        validate:
          - {name: t1, dataset: good, scope: table, checks: [row_count]}
          - {name: t2, dataset: bad, scope: table, checks: [row_count]}
        """,
    )
    assert _run(config) == ExitCode.PARTIAL_SUCCESS


def test_an_exhausted_timeout_is_eight(workspace):
    config = _write(
        workspace,
        "slow.yaml",
        """
        sources: [{name: s, files: [{alias: m, path: d.csv}]}]
        validate: [{name: t, dataset: s, scope: table, checks: [row_count]}]
        """,
    )
    assert _run(config, "--timeout", "0.001") == ExitCode.TIMEOUT_ERROR


def test_a_raising_metric_is_four(workspace, monkeypatch):
    """In-process: reaching this needs a metric that raises, and registering
    one is the whole point. The registry is process-global, so the metric is
    given a name no other test uses."""
    import heldtospec
    from heldtospec import register

    @register
    def a_metric_that_raises_on_purpose(lf):
        raise RuntimeError("deliberate failure, to reach METRIC_ERROR")

    config = _write(
        workspace,
        "boom.yaml",
        """
        sources: [{name: s, files: [{alias: m, path: d.csv}]}]
        validate:
          - name: t
            dataset: s
            scope: each_column
            checks: [a_metric_that_raises_on_purpose]
        """,
    )
    monkeypatch.chdir(workspace)
    result = heldtospec.validate(str(config))

    assert result.exit_code == ExitCode.METRIC_ERROR
    assert not result.passed


def test_every_documented_code_matches_the_enum():
    """Guards the direction behaviour cannot: a code renamed or renumbered in
    the enum, or a row added to the table with no code behind it."""
    table = (REPO_ROOT / "docs" / "CLI.md").read_text()
    documented = {
        int(code)
        for code, _ in re.findall(r"^\|\s*`(\d)`\s*\|\s*(.+?)\s*\|$", table, re.M)
    }
    assert documented, "the exit-code table in docs/CLI.md was not found"

    actual = {code.value for code in ExitCode}
    assert documented == actual, (
        f"documented but not defined: {sorted(documented - actual)}; "
        f"defined but not documented: {sorted(actual - documented)}"
    )
