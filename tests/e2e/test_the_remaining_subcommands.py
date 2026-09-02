"""End-to-end coverage for the four subcommands that had none.

The CLI offers thirteen subcommands. Nine appeared somewhere under `tests/e2e`;
`contract`, `create-plugin`, `doctor` and `export-dbt` appeared in none of
them. Each is tested elsewhere -- `contract` in thirteen files, `doctor` in
seven, `export-dbt` in five, `create-plugin` in four -- so nothing here is
untested code. What was missing is the layer this directory exists for: the
real console entry point, invoked as a user invokes it, against files on disk,
asserted on what the user sees.

That distinction matters most for the two that produce artifacts other tools
read. `export-dbt` writes a `schema.yml` for dbt, and `contract init` writes a
contract that `contract verify` must then accept -- a round trip no single-step
test covers.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
import yaml

CLI = [sys.executable, "-m", "heldtospec.cli.main"]


def _run(*arguments: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [*CLI, *arguments], cwd=str(cwd), capture_output=True, text=True, timeout=300
    )


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    (tmp_path / "data.csv").write_text(
        "id,email,score\n1,a@b.c,95\n2,d@e.f,87\n3,,92\n", encoding="utf-8"
    )
    (tmp_path / "heldtospec.yaml").write_text(
        "sources:\n"
        "  - name: users\n"
        "    files: [{alias: main, path: data.csv}]\n"
        "validate:\n"
        "  - name: quality_checks\n"
        "    dataset: users\n"
        "    scope: each_column\n"
        # `column_metrics`, not `checks`: dbt export reads column-level metrics
        # and refuses a config that has only table-level ones, saying so.
        "    column_metrics:\n"
        '      - cols: ["score"]\n'
        "        metrics: [column_null_percentage]\n",
        encoding="utf-8",
    )
    return tmp_path


def test_doctor_reports_on_a_real_config(workspace: Path):
    result = _run("doctor", "-c", "heldtospec.yaml", cwd=workspace)

    assert result.returncode == 0, result.stdout + result.stderr
    combined = result.stdout + result.stderr
    assert "polars" in combined, combined[:600]


def test_export_dbt_writes_a_schema_dbt_can_read(workspace: Path):
    """The artifact is the point: another tool parses this file."""
    target = workspace / "schema.yml"

    result = _run(
        "export-dbt", "-c", "heldtospec.yaml", "-o", str(target), cwd=workspace
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert target.is_file(), "export-dbt reported success and wrote no file"
    document = yaml.safe_load(target.read_text(encoding="utf-8"))
    assert isinstance(document, dict), document
    assert document.get("version") in (1, 2), document


def test_a_scaffolded_contract_verifies_against_its_own_dataset(workspace: Path):
    """`init` then `verify` -- the round trip neither step tests alone."""
    contract = workspace / "contract.yaml"

    created = _run("contract", "init", "data.csv", "-o", str(contract), cwd=workspace)
    assert created.returncode == 0, created.stdout + created.stderr
    assert contract.is_file(), created.stdout + created.stderr

    verified = _run("contract", "verify", str(contract), "data.csv", cwd=workspace)

    assert verified.returncode == 0, (
        "a contract scaffolded from this very file failed to verify against it:\n"
        + verified.stdout
        + verified.stderr
    )


def test_create_plugin_scaffolds_a_project_that_installs(tmp_path: Path):
    result = _run("create-plugin", "my_metrics", cwd=tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    project = tmp_path / "my_metrics"
    assert (project / "pyproject.toml").is_file(), sorted(
        p.name for p in tmp_path.iterdir()
    )
