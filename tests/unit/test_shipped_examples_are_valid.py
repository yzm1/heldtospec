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

#: Fragments composed by another config, not standalone ones. `sources.yaml`
#: carries only `datasets:` and `tasks.yaml` only `estimators:`, so neither
#: describes a runnable check on its own and both exit 1 standalone.
#:
#: `production.yaml` and `base.yaml` were in this set and are not partials.
#: production.yaml is the composed entry point -- the one config that
#: exercises `extends` and `includes` together -- and base.yaml declares
#: `extends: null` with its own dataset and task. Excluding them meant the
#: inheritance feature had no config under test at all, which is how both came
#: to reference `data/base.csv` and `data/extra.csv`, files that were never in
#: the repository.
PARTIALS = {
    "config_inheritance/sources.yaml",
    "config_inheritance/tasks.yaml",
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

#: Data contracts, not configuration. A contract declares what a dataset must
#: look like; `heldtospec contract prove` grades it and `contract verify` runs
#: it against data. Neither is `--validate-config`, which reads a config and
#: finds no `data_sources` here. The claim these files carry is checked by
#: `tests/contracts/test_the_shipped_contract_stays_defended.py`, which holds
#: the contract against the soundness register committed beside it.
CONTRACTS = {"contracts/orders.yaml"}

#: Dagster's workspace file: tells `dagster dev` to load repository.py.
ORCHESTRATOR_FILES = {"orchestration/dagster/workspace.yaml"}

EXCLUDED = (
    PARTIALS | DATA_FILES | NEEDS_ENV | NEEDS_A_PLUGIN | CONTRACTS | ORCHESTRATOR_FILES
)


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
            "heldtospec",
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
        "import custom_outputs.webhook  # registers demo_webhook\n"
        "import custom_outputs.slack    # registers example_slack\n"
        "from heldtospec.config.loader import load_configs_from_paths\n"
        "from heldtospec.validator import validate_outputs\n"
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


#: Relative data paths that resolve only from the example's own directory:
#: `File not found: data/orders.csv`. These are meant to be run by the
#: orchestrator whose folder they sit in, not from the repository root.
NEEDS_ITS_OWN_WORKING_DIRECTORY = "orchestration/"

#: Exit codes an example may legitimately produce when run from the repo root.
#: 0 is a clean run. 3 is a threshold violation, which several examples exist
#: to demonstrate -- `ex_ci_gates.yaml` documents "3 indicates a threshold
#: violation" in its own header, and the real-world configs ship data seeded
#: with the problems their gates catch.
#:
#: Everything else means the example is broken rather than illustrative: 1 is
#: a config error, 2 a data error, 4 a metric error, 5 an internal one.
RUNNABLE_EXIT_CODES = {0, 3}


def _runnable() -> list[str]:
    return [
        rel
        for rel in _candidates()
        if not rel.startswith(NEEDS_ITS_OWN_WORKING_DIRECTORY)
    ]


def test_there_are_examples_to_run():
    """Guard: an empty sweep would make the parametrised test vacuous."""
    assert len(_runnable()) >= 20


@pytest.mark.parametrize("relative_path", _runnable())
def test_the_example_actually_runs(relative_path):
    """`--validate-config` passing is not the same as the example working.

    This file already swept every example through `--validate-config`, and
    said so in its own docstring: "nothing executed them". That was still
    true, and `ex_join_validation.yaml` was the proof. It validated with
    exit 0 and could not run, for four independent reasons:

      * three tasks called `cardinality_ratio`, which needs a parent table,
        without the `references:` block that supplies one -- validation does
        not check that a metric's required arguments are reachable
      * its three `join_*.csv` data files had been written with literal
        two-character `\\n` sequences instead of newlines, so each file was
        one line and the whole file was the header
      * the `orders` source pointed at `orders.csv`, which has `user_id`,
        rather than `join_orders.csv`, which has the `customer_id` the
        config asks for

    None of that is visible to a config validator, and all of it is visible
    the moment the example is run.
    """
    result = subprocess.run(
        [sys.executable, "-m", "heldtospec", "--config", str(EXAMPLES / relative_path)],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=300,
    )

    assert result.returncode in RUNNABLE_EXIT_CODES, (
        f"{relative_path} exited {result.returncode}\n{result.stdout[-2000:]}"
    )
    assert "Traceback" not in result.stderr, relative_path


def test_the_excluded_orchestration_configs_still_exist():
    """Guard: an exclusion prefix matching nothing would silently widen."""
    skipped = [
        rel for rel in _candidates() if rel.startswith(NEEDS_ITS_OWN_WORKING_DIRECTORY)
    ]
    assert skipped, "the orchestration exclusion no longer matches anything"
