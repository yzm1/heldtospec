"""The example configs in subdirectories must validate too.

`test_examples_validate.py` globs `examples/*.yaml`, which is the top level
only. The 20 configs in subdirectories -- every `real-world/` scenario, the
cross-table and inference examples, and all three orchestration integrations --
were shipped in the sdist without any test loading them.

Each is recorded here with the directory it validates from, because that is not
the same directory for all of them. Relative source paths resolve against the
process working directory rather than against the config file, so
`real-world/ecommerce/config.yaml` needs the repository root while
`orchestration/airflow/config/customers_validation.yaml` needs its own tool
directory. Neither works from the other place. That split is a property of the
examples only in the sense that it is a property of path resolution; see
`docs/ROADMAP.md`, "Design decisions awaiting a call".

The classification guard below is the part that matters over time: a new
example config cannot be added without saying where it runs.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]

#: Validates with the repository root as the working directory.
FROM_REPO_ROOT = {
    "examples/config_inheritance/base.yaml",
    "examples/config_inheritance/production.yaml",
    "examples/cross-table/data_lake_example.yaml",
    "examples/infer/config.yaml",
    "examples/real-world/data-lake/config.yaml",
    "examples/real-world/ecommerce/config.yaml",
    "examples/real-world/finance/config.yaml",
    "examples/real-world/healthcare/config.yaml",
    "examples/real-world/iot/config.yaml",
    "examples/real-world/ml-pipeline/config.yaml",
}

#: Validates from the tool directory its own README tells you to `cd` into.
#: The config lives one level further down, in `config/`.
FROM_ITS_OWN_TREE = {
    "examples/orchestration/airflow/config/customers_validation.yaml",
    "examples/orchestration/airflow/config/orders_validation.yaml",
    "examples/orchestration/dagster/config/customers_validation.yaml",
    "examples/orchestration/dagster/config/orders_validation.yaml",
    "examples/orchestration/prefect/config/orders_validation.yaml",
    "examples/orchestration/prefect/config/output_validation.yaml",
    "examples/orchestration/prefect/config/source_validation.yaml",
}

#: Not a standalone config, mapped to why. Asserting the refusal is the honest
#: form: skipping these would let a real break in them pass unnoticed.
NOT_STANDALONE = {
    "examples/config_inheritance/sources.yaml": (
        "documented as a partial config, merged by production.yaml"
    ),
    "examples/config_inheritance/tasks.yaml": (
        "documented as a partial config, merged by production.yaml"
    ),
    "examples/data/sample.yaml": "sample data, not a config",
    "examples/orchestration/dagster/workspace.yaml": (
        "Dagster's workspace file, which tells `dagster dev` to load repository.py; "
        "not a HeldToSpec config"
    ),
    "examples/contracts/orders.yaml": (
        "a data contract, not a validation config: it declares what a dataset "
        "must look like, and `heldtospec contract prove` grades it. "
        "tests/contracts/test_the_shipped_contract_stays_defended.py holds it "
        "against the register committed beside it"
    ),
}


def _nested_configs() -> list[str]:
    listing = subprocess.run(
        ["git", "ls-files", "examples/**/*.yaml"],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return sorted(line for line in listing.stdout.split() if line)


def _validate(
    relative: str, working_directory: Path
) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["SLACK_WEBHOOK_URL"] = "https://hooks.slack.com/services/dummy"
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec.cli.main",
            "-c",
            str(_REPO_ROOT / relative),
            "--validate",
        ],
        cwd=str(working_directory),
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_every_nested_example_is_classified():
    """A new example config must say where it runs, or fail here."""
    classified = FROM_REPO_ROOT | FROM_ITS_OWN_TREE | set(NOT_STANDALONE)
    found = set(_nested_configs())

    assert found, "no nested example configs were discovered"
    assert found == classified, {
        "unclassified": sorted(found - classified),
        "listed but absent": sorted(classified - found),
    }


@pytest.mark.parametrize("relative", sorted(FROM_REPO_ROOT))
def test_validates_from_the_repository_root(relative: str):
    result = _validate(relative, _REPO_ROOT)

    assert result.returncode == 0, "\n".join(
        [f"{relative} failed from the repository root", result.stdout[-2000:]]
    )


@pytest.mark.parametrize("relative", sorted(FROM_ITS_OWN_TREE))
def test_validates_from_its_own_tool_directory(relative: str):
    tool_directory = _REPO_ROOT / Path(relative).parent.parent

    result = _validate(relative, tool_directory)

    assert result.returncode == 0, "\n".join(
        [f"{relative} failed from {tool_directory}", result.stdout[-2000:]]
    )


@pytest.mark.parametrize("relative", sorted(NOT_STANDALONE))
def test_a_partial_config_is_refused(relative: str):
    result = _validate(relative, _REPO_ROOT)

    assert result.returncode != 0, (
        f"{relative} is {NOT_STANDALONE[relative]} and should be refused; "
        "it validating cleanly means the example changed or a check stopped running"
    )
