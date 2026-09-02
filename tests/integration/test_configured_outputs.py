"""Regression tests for the `outputs:` config block.

`cli/main.py` used to iterate `config.outputs` as if it were a dict
(`.items()`), but `RootConfig.outputs` is a list of dicts. Every config with an
`outputs:` block therefore died with `AttributeError: 'list' object has no
attribute 'items'` after computing results, taking the whole configured-output
plugin system (stdout/webhook/slack/s3/...) down with it. Nothing covered this
path, so the suite stayed green.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest


def _write_project(tmpdir: Path, outputs_block: str) -> Path:
    (tmpdir / "data.csv").write_text("id,name\n1,alice\n2,bob\n", encoding="utf-8")
    config = tmpdir / "config.yaml"
    config.write_text(
        f"""
sources:
  - name: my_data
    files:
      - alias: main
        path: data.csv

validate:
  - name: quality_checks
    dataset: my_data
    scope: each_column
    checks:
      - row_count
{outputs_block}
""",
        encoding="utf-8",
    )
    return config


def _run(tmpdir: Path, config: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", str(config)],
        capture_output=True,
        text=True,
        cwd=tmpdir,
    )


def test_stdout_output_does_not_crash():
    """A config with `outputs:` must exit 0, not AttributeError."""
    with tempfile.TemporaryDirectory() as td:
        tmpdir = Path(td)
        config = _write_project(tmpdir, "\noutputs:\n  - type: stdout\n")
        result = _run(tmpdir, config)

        assert "AttributeError" not in result.stderr, result.stderr
        assert "'list' object has no attribute" not in result.stderr, result.stderr
        assert result.returncode == 0, (
            f"rc={result.returncode}\nstdout={result.stdout}\nstderr={result.stderr}"
        )


def test_csv_output_plugin_actually_writes_file():
    """The output plugin must really run, not just avoid crashing."""
    with tempfile.TemporaryDirectory() as td:
        tmpdir = Path(td)
        config = _write_project(
            tmpdir, "\noutputs:\n  - type: csv\n    path: out_results.csv\n"
        )
        result = _run(tmpdir, config)

        assert result.returncode == 0, result.stderr
        written = tmpdir / "out_results.csv"
        assert written.exists(), (
            f"csv output plugin did not write its file.\nstderr={result.stderr}"
        )
        assert "row_count" in written.read_text(encoding="utf-8")


def test_json_output_uses_versioned_public_result_envelope():
    """Configured outputs receive the same result contract as library users."""
    with tempfile.TemporaryDirectory() as td:
        tmpdir = Path(td)
        config = _write_project(
            tmpdir, "\noutputs:\n  - type: json\n    path: out_results.json\n"
        )
        result = _run(tmpdir, config)

        assert result.returncode == 0, result.stderr
        payload = json.loads((tmpdir / "out_results.json").read_text(encoding="utf-8"))
        assert payload["schema_version"] == "2.0"
        assert payload["passed"] is True
        assert payload["exit_code"] == 0
        assert payload["total_results"] == len(payload["results"])
        assert payload["metadata"]["heldtospec_version"]
        assert payload["metadata"]["timestamp"].endswith("+00:00")


def test_unknown_output_type_is_reported_not_swallowed():
    """An unregistered type fails preflight with a fixable diagnostic."""
    with tempfile.TemporaryDirectory() as td:
        tmpdir = Path(td)
        config = _write_project(tmpdir, "\noutputs:\n  - type: not_a_real_output\n")
        result = _run(tmpdir, config)

        combined = result.stdout + result.stderr
        assert "not_a_real_output" in combined
        assert "Unknown output type" in combined
        # Available types should be surfaced so the mistake is fixable.
        assert "stdout" in combined
        assert result.returncode == 1
        assert "Building dataset" not in combined


def test_output_entry_without_type_fails_preflight():
    """Malformed configured work cannot be skipped and reported as success."""
    with tempfile.TemporaryDirectory() as td:
        tmpdir = Path(td)
        config = _write_project(tmpdir, "\noutputs:\n  - path: nowhere.csv\n")
        result = _run(tmpdir, config)

        assert "AttributeError" not in result.stderr, result.stderr
        assert result.returncode == 1, result.stderr
        assert "requires a non-empty string 'type'" in result.stderr
        assert "Building dataset" not in result.stderr


@pytest.mark.parametrize(
    "example",
    ["ex_custom_outputs.yaml", "ex_join_validation.yaml", "ex_slack_output.yaml"],
)
def test_shipped_examples_with_outputs_parse_and_dispatch(example):
    """The three shipped examples that use `outputs:` all crashed before.

    Run them in --validate-config mode: it exercises config loading of the
    outputs block without needing their data files or live webhooks.
    """
    repo_root = Path(__file__).resolve().parents[2]
    example_path = repo_root / "examples" / example
    # Asserted, not skipped. These three are named here because they are the
    # shipped examples that use `outputs:`; if one is renamed or removed this
    # test would otherwise report success while covering fewer of them than it
    # claims. An over-broad exclusion in the examples sweep is exactly how the
    # config_inheritance examples came to reference data files that were never
    # in the repository.
    assert example_path.exists(), (
        f"{example} is named here as a shipped example that configures "
        f"`outputs:`, but is not in examples/"
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec",
            "-c",
            str(example_path),
            "--validate-config",
        ],
        capture_output=True,
        text=True,
        cwd=repo_root,
    )
    assert "'list' object has no attribute" not in result.stderr, result.stderr
