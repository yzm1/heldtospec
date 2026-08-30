from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_EXAMPLES_DIR = _REPO_ROOT / "examples"


def _example_configs() -> list[Path]:
    return sorted(_EXAMPLES_DIR.glob("*.yaml"))


def test_there_are_examples_to_validate() -> None:
    """Guard: an empty glob makes the parametrised test below vacuous.

    `_example_configs()` globs, so every path it yields exists and the
    `exists()` check this replaced could never fire. What it could not catch
    is the glob returning nothing at all, which produces zero test cases and
    a green run.
    """
    assert len(_example_configs()) >= 10


@pytest.mark.parametrize("config_path", _example_configs(), ids=lambda p: p.name)
def test_examples_validate_out_of_box(config_path: Path) -> None:

    # Inject dummy credentials for examples that need them
    env = os.environ.copy()
    env["SLACK_WEBHOOK_URL"] = "https://hooks.slack.com/services/dummy"

    try:
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "lydite.cli.main",
                "-c",
                str(config_path),
                "--validate",
            ],
            cwd=str(_REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except subprocess.TimeoutExpired as e:
        pytest.fail(f"Validation timed out for {config_path.name}: {e}")

    if proc.returncode != 0:
        stdout_tail = "\n".join(proc.stdout.splitlines()[-80:])
        stderr_tail = "\n".join(proc.stderr.splitlines()[-80:])
        pytest.fail(
            "\n".join(
                [
                    f"Validation failed for {config_path.name} (exit {proc.returncode})",
                    "--- stdout (tail) ---",
                    stdout_tail,
                    "--- stderr (tail) ---",
                    stderr_tail,
                ]
            )
        )
