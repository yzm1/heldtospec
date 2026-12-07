"""One failure, one report.

A missing data file was stated four times on stderr. Every layer it passed
through logged it and re-raised, and the top-level handler then logged it at
CRITICAL *and* rendered a Rich panel containing the same text:

    ERROR    Task 'Load source 'main'' failed: File not found: data/sample.csv
    ERROR    Dataset 'main' build aborted due to source load failures: File ...
    CRITICAL HeldToSpec Error: File not found: data/sample.csv
    ╭─── ❌ Data Source Error ───╮
    │ File not found: data/sample.csv                              │

Each layer does know something the others do not -- which task, which dataset
-- so the fix is not to silence them but to stop each one restating the error
it is about to hand upwards. The one layer that *swallows* the error, under
degradation, still logs it in full, because there it is the only record.

The CRITICAL line and the panel are for different readers and only one is
wanted at a time: under `--log-format json` the record is the report and a
Rich panel is noise in a structured stream; under text the panel carries the
title, guidance and options a single log line cannot.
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
        env=isolated_env(),
        timeout=300,
    )


@pytest.fixture
def missing_file_config(tmp_path):
    return _write(
        tmp_path,
        "missing.yaml",
        """
        sources: [{name: s, files: [{alias: m, path: absent.csv}]}]
        validate: [{name: t, dataset: s, scope: table, checks: [row_count]}]
        """,
    )


def test_a_missing_file_is_named_once(missing_file_config):
    completed = _run(missing_file_config)
    assert completed.returncode == ExitCode.DATA_ERROR

    stated = completed.stderr.count("File not found: absent.csv")
    assert stated == 1, f"stated {stated} times:\n{completed.stderr}"


def test_the_layers_still_say_which_task_and_dataset_failed(missing_file_config):
    """Reducing the repetition must not cost the context that made the extra
    lines worth having."""
    stderr = _run(missing_file_config).stderr
    assert "Load source 'm'" in stderr or "'s'" in stderr, stderr
    assert "build aborted" in stderr, stderr


def test_json_logging_gets_a_record_and_no_panel(missing_file_config):
    completed = _run(missing_file_config, "--log-format", "json")
    assert "╭" not in completed.stderr and "\n+---" not in completed.stderr, (
        "a Rich panel in a structured log stream:\n" + completed.stderr[-600:]
    )


def test_text_logging_gets_a_panel(missing_file_config):
    completed = _run(missing_file_config)
    # Rich draws the box in ASCII on a stream that cannot hold "╭", such as a
    # Windows pipe in cp1252.
    assert "╭" in completed.stderr or "\n+---" in completed.stderr, completed.stderr[
        -600:
    ]


def test_degradation_still_reports_the_error_in_full(tmp_path):
    """The one path that swallows the error: there the log line is the only
    record, so it must carry the whole thing."""
    (tmp_path / "d.csv").write_text("a\n1\n")
    config = _write(
        tmp_path,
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
    completed = _run(config)

    assert completed.returncode == ExitCode.PARTIAL_SUCCESS
    assert "File not found: absent.csv" in completed.stderr, completed.stderr
