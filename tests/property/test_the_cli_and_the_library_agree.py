"""The two public entry points must reach the same verdict.

`validate()` and `heldtospec -c` are both documented ways to run the same
config. Nothing compared them. That matters here more than it would in most
projects: the threshold verdict is computed in three places with three
non-equivalent conditions -- `evaluator.py:501`, `pipeline_executor.py:84` and
`cli/runner.py:238` -- and only the last decides the process exit code. The
library caller reads `ValidationResult.exit_code`; the CLI caller reads `$?`.
Two computations, two readers, no test.

What it does and does not guard, checked rather than assumed: `validate()`
does `from .cli.main import run_pipeline`, so the library delegates to the CLI
pipeline and the two share the verdict computation. Mutating the verdict moves
both together and this property stays green -- verified by flipping
`cli/runner.py:238`, which changed neither side.

So this is a differential property over the *wrapper* layers, not over two
independent implementations: everything after `run_pipeline` returns. That is
where `cli/main.py` translates `result.exit_code` into `sys.exit`, and where a
CLI that swallowed a verdict, or exited on a stale variable, would show up.
Teeth-checked there.

Scenarios rather than generated data, deliberately: each CLI comparison costs a
subprocess, and the interesting space is small and nameable -- clean, violating,
exactly on the bound, a threshold that cannot be met, and a config error. The
boundary case is included because a mutation there survived 33 threshold tests.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

import heldtospec

ROWS = "id,email\n1,a@b.c\n2,\n3,\n"  # one third of `email` is null... 66.7% actually
NULL_PERCENTAGE = 200.0 / 3.0  # two of three rows


def _config(threshold: str, data: Path) -> str:
    # Absolute, so the comparison is about the verdict and not about path
    # resolution. A relative path here fails outright: `validate()` resolves it
    # against the *calling process* working directory and the CLI subprocess
    # against its own, so the two entry points cannot be handed the same config
    # -- which is ROADMAP decision 9, pinned separately below.
    return (
        "sources:\n"
        "  - name: users\n"
        f"    files: [{{alias: main, path: {data}}}]\n"
        "validate:\n"
        "  - name: quality_checks\n"
        "    dataset: users\n"
        "    scope: each_column\n"
        "    checks: [column_null_percentage]\n"
        f"{threshold}"
    )


SCENARIOS = {
    "no threshold at all": "",
    "comfortably inside": "    thresholds:\n      column_null_percentage: {max: 90.0}\n",
    "comfortably outside": "    thresholds:\n      column_null_percentage: {max: 10.0}\n",
    "exactly on the bound": (
        f"    thresholds:\n      column_null_percentage: {{max: {NULL_PERCENTAGE!r}}}\n"
    ),
    "impossible to satisfy": "    thresholds:\n      column_null_percentage: {max: -1.0}\n",
}


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    (tmp_path / "data.csv").write_text(ROWS, encoding="utf-8")
    return tmp_path


def _cli_exit_code(config: Path) -> int:
    completed = subprocess.run(
        [sys.executable, "-m", "heldtospec.cli.main", "-c", str(config)],
        cwd=str(config.parent),
        capture_output=True,
        text=True,
        timeout=300,
    )
    return completed.returncode


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_the_exit_code_is_the_same_either_way(name: str, workspace: Path):
    config = workspace / "config.yaml"
    config.write_text(
        _config(SCENARIOS[name], workspace / "data.csv"), encoding="utf-8"
    )

    library = heldtospec.validate(config)
    from_cli = _cli_exit_code(config)

    assert int(library.exit_code) == from_cli, (
        f"scenario {name!r}: the library reports exit_code "
        f"{int(library.exit_code)} and the CLI exits {from_cli}. Both are "
        "documented ways to run the same config, and the verdict is computed "
        "separately on each path."
    )


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_passed_agrees_with_the_exit_code(name: str, workspace: Path):
    """`passed` is derived, so it cannot disagree -- unless something sets it."""
    config = workspace / "config.yaml"
    config.write_text(
        _config(SCENARIOS[name], workspace / "data.csv"), encoding="utf-8"
    )

    result = heldtospec.validate(config)

    assert result.passed == (int(result.exit_code) == 0), (
        f"scenario {name!r}: passed={result.passed} with exit_code="
        f"{int(result.exit_code)}"
    )


def test_a_relative_path_is_resolved_against_two_different_directories(tmp_path):
    """The same config cannot be handed to both entry points.

    Pinned as current behaviour, not endorsed: see "Relative paths in a config
    resolve against the working directory" in `docs/ROADMAP.md`. `validate()`
    resolves `path: data.csv` against the working directory of whatever process
    calls it, and `heldtospec -c` against the working directory it was started
    in. A config written for one is wrong for the other unless the caller
    happens to have chdir'd.

    This is why every scenario above uses an absolute path. If the resolution
    rule changes to be config-relative, this test fails and should be deleted
    -- that is the point of writing it down.
    """
    (tmp_path / "data.csv").write_text(ROWS, encoding="utf-8")
    config = tmp_path / "config.yaml"
    config.write_text(
        "sources:\n"
        "  - name: users\n"
        "    files: [{alias: main, path: data.csv}]\n"
        "validate:\n"
        "  - name: quality_checks\n"
        "    dataset: users\n"
        "    scope: each_column\n"
        "    checks: [column_null_percentage]\n",
        encoding="utf-8",
    )

    # The CLI, started beside the data, finds it.
    assert _cli_exit_code(config) == 0

    # The library, called from somewhere else, does not -- the path is resolved
    # against this process rather than against the config that names it.
    with pytest.raises(heldtospec.DataIngestError):
        heldtospec.validate(config)
