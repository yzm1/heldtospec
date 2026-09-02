"""`heldtospec -c config.yaml doctor` must actually validate that config.

It did not. The `doctor` subparser declared its own `-c/--config`, and argparse
applies a subparser's defaults *after* the parent has parsed - so the
subparser's `default=None` overwrote the value the root `-c` had already stored:

    heldtospec -c config.yaml doctor  ->  args.config = None   (silently ignored)
    heldtospec doctor -c config.yaml  ->  args.config = "..."  (worked)

The first form then printed "No configuration file provided to validate" and
exited **0**, for a configuration file it had been handed. A broken config
reported a clean bill of health.

`main.py` already branched on both orderings - its comment reads "If from root
parser (-c ... doctor)" - so the intent was there and only the value never
arrived. `doctor`'s own module docstring says "A diagnostic command that cannot
fail is no use in a setup script or CI"; for this invocation form it could not
fail.

Found by asking why `doctor` exited 0 for a config path that did not exist. The
answer looked at first like a missing check, and was actually a flag being
discarded before any check ran.
"""

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def configs(tmp_path):
    import polars as pl

    data = tmp_path / "d.parquet"
    pl.DataFrame({"v": [1.0]}).write_parquet(data)

    valid = tmp_path / "valid.yaml"
    valid.write_text(
        f"sources: [{{name: s, files: [{{alias: a, path: {data}}}]}}]\n"
        "validate: [{name: t, dataset: s, scope: table, checks: [row_count]}]\n",
        encoding="utf-8",
    )
    broken = tmp_path / "broken.yaml"
    broken.write_text(
        f"sources: [{{name: s, files: [{{alias: a, path: {data}}}]}}]\n"
        "validate: [{name: t, dataset: s, scope: table, checkz: [row_count]}]\n",
        encoding="utf-8",
    )
    return {"valid": valid, "broken": broken, "absent": tmp_path / "absent.yaml"}


def _doctor(*argv):
    completed = subprocess.run(
        [sys.executable, "-m", "heldtospec", *argv],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=200,
    )
    return completed.returncode, completed.stdout + completed.stderr


#: The two orderings argparse allows, both of which `main.py` handles.
def _forms(path):
    return {
        "root-first": ("-c", str(path), "doctor"),
        "subcommand-first": ("doctor", "-c", str(path)),
    }


@pytest.mark.parametrize("form", ["root-first", "subcommand-first"])
def test_a_broken_config_is_reported(form, configs):
    exit_code, _ = _doctor(*_forms(configs["broken"])[form])
    assert exit_code == 1, (
        f"doctor exited {exit_code} for a broken config given as {form}"
    )


@pytest.mark.parametrize("form", ["root-first", "subcommand-first"])
def test_a_missing_config_is_reported(form, configs):
    exit_code, _ = _doctor(*_forms(configs["absent"])[form])
    assert exit_code == 1


@pytest.mark.parametrize("form", ["root-first", "subcommand-first"])
def test_a_valid_config_passes(form, configs):
    """Over-correction guard: a good config must still get a clean report."""
    exit_code, _ = _doctor(*_forms(configs["valid"])[form])
    assert exit_code == 0


@pytest.mark.parametrize("form", ["root-first", "subcommand-first"])
def test_the_config_panel_says_it_looked(form, configs):
    """Exit code alone is not enough - the panel must stop claiming no config
    was provided when one was."""
    _, output = _doctor(*_forms(configs["valid"])[form])
    assert "No configuration file provided" not in output, output[-900:]


def test_the_two_forms_agree(configs):
    """The defect in one sentence: the same command, two orderings, two
    different answers."""
    for kind in ("valid", "broken", "absent"):
        forms = _forms(configs[kind])
        first, _ = _doctor(*forms["root-first"])
        second, _ = _doctor(*forms["subcommand-first"])
        assert first == second, (
            f"{kind}: -c ... doctor exited {first}, doctor -c ... exited {second}"
        )


def test_doctor_without_a_config_still_runs(configs):
    """The genuinely-no-config case keeps its message and its exit 0 - that is
    the one situation where "no configuration file provided" is true."""
    exit_code, output = _doctor("doctor")
    assert exit_code == 0
    assert "No configuration file provided" in output
