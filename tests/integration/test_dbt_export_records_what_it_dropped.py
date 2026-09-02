"""An exported dbt schema must say which checks did not survive the export.

`export-dbt` maps HeldToSpec metrics onto dbt tests. Some have no equivalent, and
those were dropped from the output. The warning said

    Found 3 unmappable metrics. See output comments for details.

and the code directly beneath it said

    # Could add comments to YAML in future enhancement

so the message pointed at something that had never been written. The exported
file is the durable artefact - it gets committed into a dbt project and read
months later - and it carried no trace of the omission. A column whose every
metric was unmappable disappeared from the schema entirely.

The details existed the whole time in `unmapped_metrics`, logged only at DEBUG.
This writes them into the file, where the person reading the schema will be.
"""

import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def exported(tmp_path):
    import polars as pl

    data = tmp_path / "d.parquet"
    pl.DataFrame({"id": [1, 2, 3], "v": [1.0, 2.0, 3.0]}).write_parquet(data)

    config = tmp_path / "c.yaml"
    config.write_text(
        f"""sources: [{{name: s, files: [{{alias: a, path: {data}}}]}}]
validate:
  - name: t
    dataset: s
    scope: each_column
    thresholds:
      column_null_percentage: {{max: 0.0}}
      column_uniqueness_percentage: {{min: 100.0}}
    column_metrics:
      - cols: [id]
        metrics: [column_null_percentage, column_uniqueness_percentage]
      - cols: [v]
        metrics: [column_entropy, column_skewness, column_kurtosis]
""",
        encoding="utf-8",
    )
    out = tmp_path / "schema.yml"
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec",
            "export-dbt",
            "-c",
            str(config),
            "-o",
            str(out),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    return out, completed.stdout + completed.stderr


def test_the_mappable_checks_are_exported(exported):
    """The premise: the export has to do its job before its omissions matter."""
    out, _ = exported
    schema = yaml.safe_load(out.read_text(encoding="utf-8"))
    tests = schema["models"][0]["columns"][0]["tests"]
    assert "not_null" in tests and "unique" in tests


def test_the_dropped_checks_are_named_in_the_file(exported):
    out, _ = exported
    text = out.read_text(encoding="utf-8")
    for metric in ("column_entropy", "column_skewness", "column_kurtosis"):
        assert metric in text, f"{metric} was dropped without trace"
    assert "v" in text, "the column whose metrics were all dropped is unnamed"


def test_the_file_says_dbt_will_not_check_them(exported):
    """Naming them is not enough - a reader needs to know the checks still run
    in HeldToSpec and simply are not represented here, or they may assume the
    coverage is gone entirely."""
    out, _ = exported
    text = out.read_text(encoding="utf-8")
    assert "NOT represented" in text
    assert "HeldToSpec" in text


def test_the_output_is_still_valid_dbt_yaml(exported):
    """A comment that broke the schema would be a worse defect than the one it
    fixes - dbt has to parse this file."""
    out, _ = exported
    schema = yaml.safe_load(out.read_text(encoding="utf-8"))
    assert schema["version"] == 2
    assert [m["name"] for m in schema["models"]] == ["s"]


def test_the_warning_no_longer_points_at_nothing(exported):
    """The message promised "output comments" that did not exist."""
    _, output = exported
    assert "unmappable metric" in output
    assert "See output comments for details" not in output


def test_a_fully_mappable_config_gets_no_comment(tmp_path):
    """Over-reporting would be its own defect: a clean export must not carry a
    caveat about nothing."""
    import polars as pl

    data = tmp_path / "d.parquet"
    pl.DataFrame({"id": [1, 2, 3]}).write_parquet(data)
    config = tmp_path / "clean.yaml"
    config.write_text(
        f"""sources: [{{name: s, files: [{{alias: a, path: {data}}}]}}]
validate:
  - name: t
    dataset: s
    scope: each_column
    thresholds:
      column_null_percentage: {{max: 0.0}}
    column_metrics:
      - cols: [id]
        metrics: [column_null_percentage]
""",
        encoding="utf-8",
    )
    out = tmp_path / "clean.yml"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec",
            "export-dbt",
            "-c",
            str(config),
            "-o",
            str(out),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert "NOT represented" not in out.read_text(encoding="utf-8")
