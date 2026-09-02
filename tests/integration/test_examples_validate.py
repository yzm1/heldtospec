from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_EXAMPLES_DIR = _REPO_ROOT / "examples"


#: Examples that are documented as *not* runnable on their own, mapped to the
#: reason. `ex_custom_outputs.yaml` uses an output type registered only when
#: `examples/custom_outputs/run_example.py` imports it, and says so in its own
#: header: "Running `heldtospec -c` on this file directly rejects
#: `example_webhook` as an unknown output type, which is correct: nothing has
#: registered it."
#:
#: This list exists because the test below was green for the wrong reason.
#: `--validate` skipped config-level checks, so it never noticed the unknown
#: output type that `--validate-config` and a real run both reject. Once
#: `--plan` and `--validate` were made to share `collect_config_issues`, the
#: example failed here -- correctly. Asserting the failure is the honest
#: version: silently skipping it would let a *real* break in this file pass
#: unnoticed.
NOT_RUNNABLE_STANDALONE = {
    "ex_custom_outputs.yaml": "example_webhook is registered by run_example.py",
}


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
                "heldtospec.cli.main",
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

    if config_path.name in NOT_RUNNABLE_STANDALONE:
        reason = NOT_RUNNABLE_STANDALONE[config_path.name]
        assert proc.returncode != 0, (
            f"{config_path.name} is documented as not standalone-runnable "
            f"({reason}) and should be rejected. It validating cleanly means "
            "either the example changed or a validator stopped checking."
        )
        return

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
