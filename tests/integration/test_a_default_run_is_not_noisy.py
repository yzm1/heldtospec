"""A successful run should not bury its result in progress narration.

Measured before this test existed: a one-metric run printed **3,032
characters** to stderr to produce a six-line table. Two thirds of that was a
single line listing all 86 registered metric names, emitted at INFO on every
run — including runs that use one of them.

The names are `heldtospec plugins list`'s job, and that command answers on stdout
where it can be piped. They are still logged, at DEBUG, so `-v` recovers them.

This test guards the volume rather than the exact lines, because the wording
of progress messages is allowed to change and the amount of it is not. The
bound is deliberately loose — roughly half what it was — so ordinary edits
pass and a regression that reintroduces a bulk dump does not.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

#: Comfortably above the ~1.2KB a default run emits today, and far below the
#: 3KB it emitted when a single line carried every metric name.
MAX_DEFAULT_STDERR_BYTES = 1800


@pytest.fixture
def config(tmp_path: Path) -> Path:
    (tmp_path / "data.csv").write_text("id,name\n1,ada\n2,grace\n")
    path = tmp_path / "config.yaml"
    path.write_text(
        f"""sources:
  - name: s
    files: [{{alias: a, path: {tmp_path / "data.csv"}}}]
validate:
  - name: t
    dataset: s
    scope: table
    checks: [row_count]
"""
    )
    return path


def _run(config: Path, *flags: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", str(config), *flags],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=300,
    )


def test_the_run_succeeds(config):
    """Guard: a failing run would make the assertions below meaningless."""
    assert _run(config).returncode == 0


def test_a_piped_result_table_does_not_truncate_the_metric_name(config):
    """CI captures stdout, and Rich guesses 80 columns without a terminal.

    At 80 the table truncated the column a reader most needs: `row_count`
    rendered as `row_cou…` and `task_name` as `task_na…`. A data-quality gate
    is read from CI logs more often than from a terminal, so that guess
    applied to the common case, not an edge one. This test is what makes the
    fixed width real -- writing the table is not enough if it is unreadable.
    """
    result = _run(config)

    assert "row_count" in result.stdout, (
        "the metric name is truncated in piped output again; Rich is back to "
        "guessing 80 columns"
    )
    assert "task_name" in result.stdout
    assert "…" not in result.stdout.splitlines()[2], "the header row is being truncated"


def test_a_default_run_does_not_list_every_registered_metric(config):
    result = _run(config)

    assert "column_kurtosis" not in result.stderr, (
        "a default run is listing every registered metric name again. That is "
        "`heldtospec plugins list`'s job, and it put 2KB on stderr for a run using "
        "one metric."
    )


def test_a_default_run_keeps_its_stderr_modest(config):
    result = _run(config)

    assert len(result.stderr) <= MAX_DEFAULT_STDERR_BYTES, (
        f"a one-metric run now writes {len(result.stderr)} bytes of stderr, "
        f"past the {MAX_DEFAULT_STDERR_BYTES} allowed. It was 3,032 before the "
        "metric-name dump moved to DEBUG; something bulky is being logged "
        "again on the default path."
    )


def test_verbose_still_recovers_the_names(config):
    """Moved, not deleted -- the information is still reachable."""
    result = _run(config, "-v")

    assert "Registered metric names" in result.stderr
    assert "column_kurtosis" in result.stderr


def test_quiet_says_nothing_on_a_clean_run(config):
    result = _run(config, "--quiet")

    assert result.returncode == 0
    assert "INFO" not in result.stderr
