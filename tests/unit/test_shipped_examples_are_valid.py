"""Every example config this repo ships must survive `--validate-config`.

Examples are the first thing a new user copies, and nothing executed them.
Sweeping all of them turned up `ex_join_validation.yaml` carrying two mistakes:

    - name: cardinality_ratio
      parameters:
        ...
        min: 0            # not a parameter of that metric

    outputs:
      - type: console     # there is no `console` output; the name is `stdout`

The second passed `--validate-config` at the time, because output types were
the one named reference that command did not check.

Partials meant for `extends:`/`includes:` and data files that happen to be YAML
are excluded by name, not by catching failures - a sweep that swallowed errors
would have reported this file as fine.
"""

import pathlib
import subprocess
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
EXAMPLES = REPO_ROOT / "examples"

#: Fragments composed by another config, not standalone ones.
PARTIALS = {
    "config_inheritance/base.yaml",
    "config_inheritance/sources.yaml",
    "config_inheritance/tasks.yaml",
    "config_inheritance/production.yaml",
}

#: YAML that is sample *data*, not configuration.
DATA_FILES = {"data/sample.yaml"}

#: Needs a secret in the environment to resolve `${SLACK_WEBHOOK_URL}`; the
#: error it gives without one is correct behaviour, not a broken example.
NEEDS_ENV = {"ex_slack_output.yaml"}

#: Names an output that only `examples/custom_outputs/` registers, so it is
#: valid once those modules are imported and not before. Its own header says
#: so, and `run_example.py` is how it is meant to be run. Rejecting it
#: standalone is the output-type check working, not a broken example -
#: `test_custom_outputs_example_is_valid_once_imported` covers the real claim.
NEEDS_A_PLUGIN = {"ex_custom_outputs.yaml"}

EXCLUDED = PARTIALS | DATA_FILES | NEEDS_ENV | NEEDS_A_PLUGIN


def _candidates() -> list[str]:
    found = []
    # `rglob`, not two fixed depths. The original pair of globs reached
    # `examples/*.yaml` and `examples/*/*.yaml` and stopped there, so the seven
    # orchestration configs under `examples/orchestration/*/config/` were never
    # swept - a sweep that decides its own reach by hand grows blind spots as
    # the tree does.
    for path in sorted(EXAMPLES.rglob("*.yaml")) + sorted(EXAMPLES.rglob("*.yml")):
        rel = path.relative_to(EXAMPLES).as_posix()
        if rel not in EXCLUDED:
            found.append(rel)
    return found


def test_there_are_examples_to_check():
    """Guard: if the glob stops matching, every case below vanishes silently."""
    assert len(_candidates()) >= 15


def test_the_sweep_reaches_nested_examples():
    """Specifically: the orchestration configs, which two fixed globs missed."""
    found = _candidates()
    assert any(name.startswith("orchestration/") for name in found), found[:5]


def test_every_exclusion_still_exists():
    """An exclusion for a file that has been deleted or renamed hides its
    replacement from the sweep."""
    missing = sorted(name for name in EXCLUDED if not (EXAMPLES / name).exists())
    assert missing == [], f"excluded from the sweep but not present: {missing}"


@pytest.mark.parametrize("relative_path", _candidates())
def test_the_example_validates(relative_path):
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "lydite",
            "-c",
            f"examples/{relative_path}",
            "--validate-config",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, (
        f"examples/{relative_path} does not validate:\n"
        f"{completed.stdout[-700:]}\n{completed.stderr[-700:]}"
    )


def test_custom_outputs_example_is_valid_once_imported():
    """The excluded example, checked the way it is meant to be used.

    Excluding it from the sweep would otherwise drop the coverage entirely;
    what it actually promises is that importing the modules in
    `examples/custom_outputs/` makes the config valid.
    """
    import subprocess
    import sys

    script = (
        "import sys; sys.path.insert(0, 'examples')\n"
        "import custom_outputs.webhook  # registers example_webhook\n"
        "import custom_outputs.slack    # registers example_slack\n"
        "from lydite.config.loader import load_configs_from_paths\n"
        "from lydite.validator import validate_outputs\n"
        "from pathlib import Path\n"
        "cfg = load_configs_from_paths([Path('examples/ex_custom_outputs.yaml')])\n"
        "issues = []\n"
        "validate_outputs(cfg, issues)\n"
        "print('ISSUES', [i.message for i in issues])\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr[-1200:]
    assert "ISSUES []" in completed.stdout, completed.stdout[-600:]
