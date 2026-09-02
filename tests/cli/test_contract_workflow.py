"""The `contract init` -> `contract verify` workflow, end to end.

The documented contract workflow had never worked. Running `heldtospec contract
init` on a CSV and then `heldtospec contract verify` on the contract it produced,
against the very data it was generated from, failed at three separate layers::

    AttributeError: 'dict' object has no attribute 'name'          # mapper
    Metric 'column_null_percentage' not found.
        Available metrics: None registered.                        # main.py
    AllowedValues.__call__() got an unexpected keyword argument
        'column'                                                   # generator

The first two are fixed here. The third lives in `contracts/generator.py`,
which emits parameter names the metric callables do not accept, and is
recorded for that file's own audit - so `verify` is asserted to get as far as
running metrics rather than to pass outright.

Subprocesses on purpose: exit codes are the contract under test.
"""

import subprocess
import sys

import polars as pl
import pytest


@pytest.fixture
def data_csv(tmp_path):
    path = tmp_path / "d.csv"
    pl.DataFrame({"id": [1, 2, 3], "name": ["a", "b", "c"]}).write_csv(path)
    return path


def run_cli(*args, timeout=300):
    return subprocess.run(
        [sys.executable, "-m", "heldtospec.cli.main", *map(str, args)],
        capture_output=True,
        text=True,
        timeout=timeout,
    )


class TestContractInit:
    def test_init_writes_a_contract(self, tmp_path, data_csv):
        out = tmp_path / "c.yaml"
        result = run_cli("contract", "init", data_csv, "--name", "ds", "-o", out)
        assert result.returncode == 0, result.stdout + result.stderr
        assert out.exists()
        assert "contract:" in out.read_text(encoding="utf-8")

    def test_init_accepts_any_format_ingest_supports(self, tmp_path):
        """`.jsonl` used to fall through to read_parquet: 'must end with PAR1'."""
        src = tmp_path / "d.jsonl"
        pl.DataFrame({"a": [1, 2]}).write_ndjson(src)
        out = tmp_path / "c.yaml"

        result = run_cli("contract", "init", src, "--name", "ds", "-o", out)
        assert result.returncode == 0, result.stdout + result.stderr
        assert "PAR1" not in result.stdout + result.stderr
        assert out.exists()

    def test_an_unsupported_file_is_reported_clearly(self, tmp_path):
        src = tmp_path / "notes.txt"
        src.write_text("just prose\n", encoding="utf-8")
        result = run_cli(
            "contract", "init", src, "--name", "ds", "-o", tmp_path / "c.yaml"
        )
        assert result.returncode != 0
        assert "Unsupported file type" in result.stdout + result.stderr

    def test_a_failed_write_is_reported(self, data_csv):
        """`main.py` discarded the result and exited 0 regardless."""
        result = run_cli(
            "contract",
            "init",
            data_csv,
            "--name",
            "ds",
            "-o",
            "/nonexistent-dir/c.yaml",
        )
        assert result.returncode != 0, "a failed write reported success"
        assert "Could not write contract" in result.stdout + result.stderr

    def test_init_to_stdout(self, data_csv):
        result = run_cli("contract", "init", data_csv, "--name", "ds")
        assert result.returncode == 0
        assert "contract:" in result.stdout


class TestContractVerify:
    @pytest.fixture
    def contract(self, tmp_path, data_csv):
        out = tmp_path / "c.yaml"
        result = run_cli("contract", "init", data_csv, "--name", "ds", "-o", out)
        assert result.returncode == 0, result.stdout + result.stderr
        return out

    def test_verify_does_not_crash(self, contract, data_csv):
        """The mapper raised AttributeError on every generated contract."""
        result = run_cli("contract", "verify", contract, data_csv)
        combined = result.stdout + result.stderr
        assert "AttributeError" not in combined, combined[-2000:]
        assert "'dict' object has no attribute" not in combined

    def test_verify_loads_the_metric_registry(self, contract, data_csv):
        """Every check failed with "Available metrics: None registered."."""
        result = run_cli("contract", "verify", contract, data_csv)
        combined = result.stdout + result.stderr
        assert "None registered" not in combined, (
            "contract verify ran the pipeline with an empty metric registry"
        )
        assert "not found. Available metrics" not in combined

    def test_lint_accepts_a_generated_contract(self, contract):
        result = run_cli("contract", "lint", contract)
        assert result.returncode == 0, result.stdout + result.stderr
        assert "is valid" in result.stdout

    def test_lint_rejects_a_broken_contract(self, tmp_path):
        bad = tmp_path / "bad.yaml"
        bad.write_text("contract:\n  not_a_real_field: 1\n", encoding="utf-8")
        result = run_cli("contract", "lint", bad)
        assert result.returncode != 0

    def test_docs_renders_a_generated_contract(self, contract, tmp_path):
        out = tmp_path / "c.md"
        result = run_cli("contract", "docs", contract, "-o", out)
        assert result.returncode == 0, result.stdout + result.stderr
        assert out.exists() and out.read_text(encoding="utf-8").strip()
