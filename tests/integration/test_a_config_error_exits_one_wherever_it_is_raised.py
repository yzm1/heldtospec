"""One exception class, one exit code, whenever it is raised.

`ConfigError` raised while loading a config exits 1, CONFIG_ERROR. Raised
while a task runs -- `windowed` discovering its `timestamp_col` is a String,
say -- it was swallowed into a `TaskResult` and the run exited 4,
METRIC_ERROR. The same class gave a different exit code depending on how far
the run had got, and a CI job branching on the code was told a metric had
failed when the configuration was wrong.

`pipeline_executor` already made this call twice, for `TimeoutExpiredError`
and `OperationCancelledError`, with a comment saying why: those end the *run*
rather than describing a task that failed on its data, and swallowing them
reported exit 4 for a run that had timed out. A `ConfigError` belongs in that
set by the same argument -- and unlike a data failure there is nothing to
degrade gracefully towards, because a wrong config is just as wrong on the
next task.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap

import pytest

from heldtospec.errors import ExitCode
from tests.conftest import isolated_env


def _write(tmp_path, name, body):
    path = tmp_path / name
    path.write_text(textwrap.dedent(body))
    return path


def _run(config, *extra):
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", str(config), *extra],
        capture_output=True,
        text=True,
        cwd=config.parent,
        env=isolated_env(HELDTOSPEC_LOG_LEVEL="CRITICAL"),
        timeout=300,
    )


@pytest.fixture
def data(tmp_path):
    (tmp_path / "d.csv").write_text("ts,n\n2024-01-01,1\n2024-01-02,2\n")
    return tmp_path


def test_a_config_error_found_at_load_exits_one(data):
    config = _write(
        data,
        "bad_key.yaml",
        """
        sources: [{name: s, files: [{alias: m, path: d.csv}]}]
        nonsense_key: 1
        validate: [{name: t, dataset: s, scope: table, checks: [row_count]}]
        """,
    )
    assert _run(config).returncode == ExitCode.CONFIG_ERROR


def test_a_config_error_found_while_running_exits_one_too(data):
    """The defect: `ts` is a String, which `windowed` cannot use, and this is
    only discoverable once the data is loaded."""
    config = _write(
        data,
        "wrong_dtype.yaml",
        """
        sources: [{name: s, files: [{alias: m, path: d.csv}]}]
        validate:
          - name: t
            dataset: s
            scope: windowed
            scope_options: {timestamp_col: ts, window_size: "2d"}
            checks: [row_count]
        """,
    )
    completed = _run(config)

    assert completed.returncode == ExitCode.CONFIG_ERROR, completed.stderr[-500:]
    assert "must be Date or Datetime" in completed.stderr, completed.stderr[-500:]


def test_a_metric_that_raises_is_still_a_metric_error(data, monkeypatch, request):
    """The distinction this rests on: a metric failing on data is not a config
    error, and must keep its own code."""
    import heldtospec
    from heldtospec import register
    from heldtospec.registry import _REGISTRY

    @register
    def a_metric_that_raises_here(lf):
        raise RuntimeError("deliberate failure")

    # Removed at the end: the registry is process-global, and
    # `test_no_metric_silently_excuses_itself_from_the_sweep` walks every
    # registered metric asserting none raises on an ordinary frame. A metric
    # whose whole job is to raise fails that sweep in whichever unrelated file
    # shares the worker -- which today it does not, by the luck of how
    # `--dist loadfile` allocates.
    request.addfinalizer(lambda: _REGISTRY.pop("a_metric_that_raises_here", None))

    config = _write(
        data,
        "raising.yaml",
        """
        sources: [{name: s, files: [{alias: m, path: d.csv}]}]
        validate:
          - name: t
            dataset: s
            scope: each_column
            checks: [a_metric_that_raises_here]
        """,
    )
    # The subprocess cases get this from `cwd=config.parent`; in-process the
    # relative `path: d.csv` resolves against the test's directory instead.
    monkeypatch.chdir(data)
    result = heldtospec.validate(str(config))
    assert result.exit_code == ExitCode.METRIC_ERROR


def test_degradation_still_reports_partial_success_for_a_data_failure(data):
    """Re-raising a ConfigError must not make degradation stricter about the
    thing it exists for: a source that could not be read."""
    config = _write(
        data,
        "degraded.yaml",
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
    assert _run(config).returncode == ExitCode.PARTIAL_SUCCESS


def test_a_healthy_run_and_a_breach_are_unaffected(data):
    ok = _write(
        data,
        "ok.yaml",
        """
        sources: [{name: s, files: [{alias: m, path: d.csv}]}]
        validate: [{name: t, dataset: s, scope: table, checks: [row_count]}]
        """,
    )
    assert _run(ok).returncode == ExitCode.SUCCESS

    breach = _write(
        data,
        "breach.yaml",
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
    assert _run(breach).returncode == ExitCode.THRESHOLD_VIOLATION
