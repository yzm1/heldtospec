"""The CLI must not crash on an output stream that cannot hold its symbols.

On Windows a pipe or a redirect gets the ANSI code page, usually cp1252. The
first status line with a check mark raised UnicodeEncodeError, which the CLI
reported as its own bug and exit 5. `heldtospec doctor > out.txt` failed that
way, and so did nearly a hundred tests on the first Windows CI run.

An ASCII locale reproduces the same failure on Linux and macOS, so this file
holds the fix on every platform.
"""

from __future__ import annotations

import os
import subprocess
import sys

BUG_PANEL = "This may be a bug"


def _doctor(tmp_path, **env: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "doctor"],
        cwd=tmp_path,
        env={**os.environ, **env},
        capture_output=True,
        timeout=120,
    )


def test_a_narrow_locale_prints_a_substitute_rather_than_crashing(tmp_path):
    completed = _doctor(
        tmp_path,
        LC_ALL="C",
        LANG="C",
        PYTHONUTF8="0",
        PYTHONCOERCECLOCALE="0",
        PYTHONIOENCODING="",
    )
    # Still ASCII: whoever reads the pipe decodes it with the same encoding.
    out = completed.stdout.decode("ascii")

    assert completed.returncode == 0, completed.stderr.decode("ascii", "replace")
    assert BUG_PANEL not in out
    assert "Dependencies" in out


def test_the_windows_code_page_does_not_crash_either(tmp_path):
    completed = _doctor(tmp_path, PYTHONIOENCODING="cp1252")
    out = completed.stdout.decode("cp1252")

    assert completed.returncode == 0, completed.stderr.decode("cp1252", "replace")
    assert BUG_PANEL not in out
    assert "Dependencies" in out
