"""dbt export must say when it emits a stricter test than the config asks for.

`column_null_percentage` and `column_uniqueness_percentage` are percentages
carrying a threshold; dbt's `not_null` and `unique` are absolute. The class
docstring calls the mapping deliberately approximate and it is -- dbt has no
"90% unique" test, so exporting `unique` is the useful reading.

What was missing is saying so. A config asking `min: 90.0` produced a dbt
`unique` test with nothing to indicate the exported suite is stricter than its
source, so data at 95% passed heldtospec and failed dbt with no explanation. The
exporter already had that mechanism for metrics it could not map at all;
metrics it mapped *too strongly* went unremarked.

The mapping is unchanged. Only the silence is.
"""

import subprocess
import sys

import polars as pl
import pytest

CONFIG = """version: "0.2"
sources:
  - name: main
    files:
      - alias: main
        path: {path}
validate:
  - name: t
    dataset: main
    scope: columns
    columns:
      id:
        - name: column_uniqueness_percentage
      amount:
        - name: column_null_percentage
    thresholds:
      column_uniqueness_percentage: {{min: {unique}}}
      column_null_percentage: {{max: {nulls}}}
"""


@pytest.fixture
def data(tmp_path):
    pl.DataFrame({"id": range(20), "amount": [1.0] * 20}).write_csv(tmp_path / "d.csv")
    return tmp_path


def _export(directory, unique, nulls, name):
    config = directory / f"{name}.yaml"
    config.write_text(
        CONFIG.format(path=directory / "d.csv", unique=unique, nulls=nulls)
    )
    out = directory / f"{name}.yml"
    result = subprocess.run(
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
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return out.read_text(), result.stdout + result.stderr


def test_a_partial_threshold_is_declared_as_stricter(data):
    exported, output = _export(data, unique="90.0", nulls="5.0", name="loose")

    assert "STRICTER" in exported, exported
    assert "column_uniqueness_percentage" in exported
    assert "column_null_percentage" in exported
    assert "stricter dbt test" in output


def test_an_absolute_threshold_says_nothing(data):
    """Guard: warning on every export would make the test above meaningless."""
    exported, output = _export(data, unique="100.0", nulls="0.0", name="exact")

    assert "STRICTER" not in exported, exported
    assert "stricter dbt test" not in output


@pytest.mark.parametrize(
    ("unique", "nulls", "name"), [("90.0", "5.0", "a"), ("100.0", "0.0", "b")]
)
def test_the_dbt_tests_are_still_emitted_either_way(data, unique, nulls, name):
    """The mapping is deliberate and unchanged; only the note is new."""
    exported, _ = _export(data, unique=unique, nulls=nulls, name=name)

    assert "unique" in exported
    assert "not_null" in exported
