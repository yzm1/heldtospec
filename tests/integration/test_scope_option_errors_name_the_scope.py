"""An error about `scope_options` must name the scope the user wrote.

Several scope names are aliases. The message reported only the canonical name,
so a config saying `scope: grouped` produced

    Invalid 'scope_options' for 'per_group' scope in task 't'

and someone grepping their own config for `per_group` found nothing. Four of the
seventeen registered scopes behaved this way. The canonical name is still shown
alongside, because that is what the documentation indexes on.

The wider sweep this came from found nothing else: all seventeen scopes were run
with no `scope_options` at all, and every one either ran cleanly or failed at
config time with a clear message and exit 1. None failed late, crashed, or
reported a runtime error for a configuration mistake.
"""

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

#: Scopes that need options, and the canonical name each resolves to.
NEEDS_OPTIONS = {
    "column_range": "column_range",
    "correlation": "correlation",
    "grouped": "per_group",
    "grouped_column_iterative": "per_group",
    "partitioned": "partitioned",
    "per_group": "per_group",
    "predictor_target_correlation": "correlation",
    "sampled": "sampled",
    "slice_column_iterative": "column_range",
    "windowed": "windowed",
}

#: Scopes that are complete with no options at all.
NEEDS_NOTHING = [
    "aggregate",
    "column_global",
    "columns",
    "each_column",
    "each_row",
    "slice_aggregate",
    "table",
]


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    import datetime as dt

    import polars as pl

    path = tmp_path_factory.mktemp("scopes") / "d.parquet"
    pl.DataFrame(
        {
            "g": ["x", "x", "y", "y"],
            "v": [1.0, 2.0, 3.0, 4.0],
            "w": [4.0, 3.0, 2.0, 1.0],
            "t": [dt.datetime(2024, 1, day) for day in (1, 2, 3, 4)],
        }
    ).write_parquet(path)
    return path


def _run(tmp_path, data, scope):
    config = tmp_path / "c.yaml"
    config.write_text(
        f"sources: [{{name: s, files: [{{alias: a, path: {data}}}]}}]\n"
        f"validate: [{{name: t, dataset: s, scope: {scope}, checks: [row_count]}}]\n",
        encoding="utf-8",
    )
    completed = subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", str(config)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    return completed.returncode, completed.stdout + completed.stderr


def test_the_sweep_covers_every_registered_scope():
    """Derived from the registry, so a new scope is noticed here rather than
    going unswept - findings 449 and 462."""
    from heldtospec.scopes.strategies import _SCOPE_REGISTRY

    covered = set(NEEDS_OPTIONS) | set(NEEDS_NOTHING)
    assert set(_SCOPE_REGISTRY) == covered, (
        f"unswept: {sorted(set(_SCOPE_REGISTRY) - covered)}; "
        f"stale: {sorted(covered - set(_SCOPE_REGISTRY))}"
    )


@pytest.mark.parametrize("scope", sorted(NEEDS_OPTIONS))
def test_the_error_names_what_the_user_wrote(scope, tmp_path, data):
    exit_code, output = _run(tmp_path, data, scope)
    assert exit_code == 1, f"expected a config error, got {exit_code}"
    assert f"'{scope}'" in output, (
        f"the error never mentions '{scope}', which is what the config says"
    )


@pytest.mark.parametrize("scope", sorted(NEEDS_OPTIONS))
def test_the_canonical_name_is_still_there(scope, tmp_path, data):
    """Dropping it would break anyone matching on the documented name."""
    _, output = _run(tmp_path, data, scope)
    assert f"'{NEEDS_OPTIONS[scope]}'" in output


@pytest.mark.parametrize("scope", sorted(NEEDS_OPTIONS))
def test_the_alias_note_appears_only_for_an_alias(scope, tmp_path, data):
    """A scope whose written name *is* the canonical one must not be told it is
    an alias of itself."""
    _, output = _run(tmp_path, data, scope)
    is_alias = scope != NEEDS_OPTIONS[scope]
    assert ("alias of" in output) is is_alias, output[-400:]


@pytest.mark.parametrize("scope", NEEDS_NOTHING)
def test_a_scope_needing_no_options_still_runs(scope, tmp_path, data):
    """The other half of the sweep, and the guard against over-strictness."""
    exit_code, output = _run(tmp_path, data, scope)
    assert exit_code == 0, output[-800:]
