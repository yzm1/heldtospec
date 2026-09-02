"""A mistake in a config file is not an internal error, and should not read
like one.

Sweeping the CLI's failure modes - a missing column, a wrong dtype, an
unparseable file, an unwritable output - every one answered with a clean
message. One did not. An invalid `regex_match` pattern produced this, which is
everything the user needs:

    ERROR [heldtospec] Metric 'regex_match' FAILED: Invalid regex pattern
    '[unclosed': unterminated character set at position 0

followed by twenty lines of `re/_parser.py` frames and installation paths,
logged twice - once by the registry's metric wrapper and again by the execution
runner, which had already been handed the same text.

The traceback is not gone, it is at DEBUG. `--log-level DEBUG` still produces
the whole chain. What is deliberately kept at ERROR is the runner's
`except Exception` handler: the two above catch failures a config caused, where
the stack is noise, and that one is reached when something happened that nobody
predicted, where the stack is the report.
"""

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

CONFIG = """version: '0.2'
sources: [{name: m, files: [{alias: m, path: d.csv}]}]
validate:
  - name: t
    dataset: m
    scope: each_column
    column_metrics:
      - cols: [b]
        metrics:
          - name: regex_match
            parameters: {pattern: '[unclosed'}
"""


@pytest.fixture
def bad_regex_run(tmp_path):
    (tmp_path / "d.csv").write_text("a,b\n1,x\n2,y\n")
    (tmp_path / "c.yaml").write_text(CONFIG)

    def run(*extra: str):
        return subprocess.run(
            [sys.executable, "-m", "heldtospec", "-c", "c.yaml", *extra],
            cwd=tmp_path,
            capture_output=True,
            text=True,
        )

    return run


def test_the_message_says_what_is_wrong(bad_regex_run):
    """Guard: the point is a clean message, not a quiet one."""
    combined = _both(bad_regex_run())
    assert "regex_match" in combined
    assert "[unclosed" in combined
    assert "unterminated character set" in combined


def test_no_traceback_by_default(bad_regex_run):
    combined = _both(bad_regex_run())
    assert "Traceback (most recent call last)" not in combined


def test_no_installation_paths_by_default(bad_regex_run):
    """Frames from `re/_parser.py` and `site-packages` tell a user nothing and
    expose where the machine keeps its libraries."""
    combined = _both(bad_regex_run())
    assert "site-packages" not in combined
    assert "/usr/local/lib/python" not in combined


def test_debug_still_has_the_whole_chain(bad_regex_run):
    """Moved, not removed - otherwise this trades one problem for another."""
    combined = _both(bad_regex_run("--log-level", "DEBUG"))
    assert "Traceback (most recent call last)" in combined
    assert "unterminated character set" in combined


def _both(completed) -> str:
    return completed.stdout + completed.stderr
