"""`lineage impact --column` must say why a real column is not in the graph.

Column nodes are added only for sources that list `cols:` explicitly. A source
that reads every column contributes none. So a column that genuinely exists in
the data *and* is genuinely checked still gets:

    Error: Column 's.v' is not in this config's lineage graph.

which is true, unhelpful, and indistinguishable from the message for a column
that does not exist at all. The user is told their real column is missing and
given nowhere to go - the half-an-error that finding 468 records for
`heldtospec init`.

The precondition is now stated with the error. The rest of the lineage sweep
found nothing: all four subcommands answer `--help` with exit 0, `show` and
`validate` exit 1 on a missing config, `impact` and `deps` report their required
arguments and exit 2, and none of them produced a traceback.
"""

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def configs(tmp_path_factory):
    import polars as pl

    base = tmp_path_factory.mktemp("lineage")
    data = base / "d.parquet"
    pl.DataFrame({"id": [1, 2], "v": [1.0, 2.0]}).write_parquet(data)

    implicit = base / "implicit.yaml"
    implicit.write_text(
        f"sources: [{{name: s, files: [{{alias: a, path: {data}}}]}}]\n"
        "validate:\n"
        "  - {name: t, dataset: s, scope: each_column, checks: [column_mean]}\n",
        encoding="utf-8",
    )
    explicit = base / "explicit.yaml"
    explicit.write_text(
        f"sources: [{{name: s, files: [{{alias: a, path: {data}, cols: [id, v]}}]}}]\n"
        "validate:\n"
        "  - {name: t, dataset: s, scope: each_column, checks: [column_mean]}\n",
        encoding="utf-8",
    )
    return {"implicit": implicit, "explicit": explicit}


def _impact(config, *target):
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec",
            "lineage",
            "impact",
            "-c",
            str(config),
            *target,
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=200,
    )
    return completed.returncode, completed.stdout + completed.stderr


def test_the_premise_a_column_source_produces_no_column_nodes(configs):
    """If this stops being true the rest of the file is describing behaviour
    that no longer exists."""
    exit_code, _ = _impact(configs["implicit"], "--column", "s.v")
    assert exit_code == 1


def test_the_error_states_the_precondition(configs):
    _, output = _impact(configs["implicit"], "--column", "s.v")
    assert "lists them explicitly" in output, output[-500:]
    assert "cols:" in output


def test_the_error_offers_the_alternative(configs):
    """`--dataset` is the thing that works without changing the config, so the
    message points at it."""
    _, output = _impact(configs["implicit"], "--column", "s.v")
    assert "--dataset" in output


def test_a_listed_column_still_resolves(configs):
    """The guard against over-correction: the supported case must keep
    working."""
    exit_code, output = _impact(configs["explicit"], "--column", "s.v")
    assert exit_code == 0, output[-500:]


def test_a_column_that_does_not_exist_still_fails(configs):
    """Explaining the precondition must not turn a genuine typo into a pass."""
    exit_code, _ = _impact(configs["explicit"], "--column", "s.nosuch")
    assert exit_code == 1


def test_a_dataset_target_is_unaffected(configs):
    """The advice has to be true: `--dataset` works on the config that could not
    resolve a column."""
    exit_code, output = _impact(configs["implicit"], "--dataset", "s")
    assert exit_code == 0
    assert "Impact Analysis" in output


def test_the_hint_is_only_for_columns(configs):
    """A dataset typo must not be told to add `cols:` - that would send the user
    somewhere irrelevant."""
    _, output = _impact(configs["implicit"], "--dataset", "nosuchdataset")
    assert "lists them explicitly" not in output
