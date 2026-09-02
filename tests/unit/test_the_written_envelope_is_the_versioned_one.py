"""What lands on disk must carry the version the release gate checks.

`release.yml` asserts `ValidationResult.schema_version` equals the version
documented in `API_VERSIONING.md`. That checks the class attribute. The three
tests that check the *written* document -- in `test_configured_outputs.py`,
`test_output_plugins.py` and `test_s3_output.py` -- each assert the literal
`"2.0"`. Nothing ties the two together, so a writer that stamped a constant
while the class moved on would satisfy every one of them.

Also recorded here: `--format json` and `--format yaml` carry no
`schema_version` at all. That is current behaviour, not an accident this test
is fixing -- see "Design decisions awaiting a call" in `docs/ROADMAP.md`, where
the three-way split between the configured envelope and the two `--format`
shapes is the open question. If a change makes those documents versioned, this
test should fail and be updated, which is the point of writing it down.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import polars as pl
import yaml

from heldtospec.api import ValidationResult
from heldtospec.output import output_registry

REPO_ROOT = Path(__file__).resolve().parents[2]


def _result() -> ValidationResult:
    return ValidationResult(
        results=pl.DataFrame(
            {
                "task_name": ["t"],
                "metric": ["row_count"],
                "column": [None],
                "value": [3.0],
            }
        )
    )


def test_the_configured_json_output_stamps_the_class_version(tmp_path):
    target = tmp_path / "results.json"

    output_registry.get("json")().write(_result(), {"path": str(target)})

    envelope = json.loads(target.read_text(encoding="utf-8"))
    assert envelope["schema_version"] == ValidationResult.schema_version, (
        f"the written envelope says {envelope['schema_version']!r} and the class "
        f"says {ValidationResult.schema_version!r}; the release gate checks the "
        "class, so a consumer would be told the wrong version"
    )


def _run_format(fmt: str, tmp_path: Path) -> Path:
    data = tmp_path / "data.csv"
    data.write_text("id,email\n1,a@b.c\n2,\n", encoding="utf-8")
    config = tmp_path / "heldtospec.yaml"
    config.write_text(
        "sources:\n"
        "  - name: users\n"
        "    files: [{alias: main, path: data.csv}]\n"
        "validate:\n"
        "  - name: checks\n"
        "    dataset: users\n"
        "    scope: each_column\n"
        "    checks: [column_null_percentage]\n",
        encoding="utf-8",
    )
    out = tmp_path / f"cli.{fmt}"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec.cli.main",
            "-c",
            str(config),
            "--format",
            fmt,
            "--out",
            str(out),
        ],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        timeout=300,
    )
    return out


def test_the_format_documents_are_the_unversioned_ones(tmp_path):
    """Recorded, not endorsed: see ROADMAP, decisions awaiting a call."""
    as_json = json.loads(_run_format("json", tmp_path).read_text(encoding="utf-8"))
    as_yaml = yaml.safe_load(_run_format("yaml", tmp_path).read_text(encoding="utf-8"))

    assert isinstance(as_json, list), type(as_json)
    assert "schema_version" not in as_json[0], as_json[0].keys()
    assert isinstance(as_yaml, dict), type(as_yaml)
    assert "schema_version" not in as_yaml, sorted(as_yaml)
