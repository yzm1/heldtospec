"""`contract lint` must catch a column type no data can match.

A contract declaring `type: not_a_type` passed lint -- "✓ Contract 'dataset'
(v0.0.1) is valid" -- and then failed verification with "✗ Data failed
contract verification". The data was fine. `schema_match` scored 0.0 against
an expected 1.0 because nothing can have that type, so a defect in the
contract was reported as a defect in the data, sending the wrong person to
investigate. Catching it is what lint is for.

There is no closed vocabulary to check against. `_normalize_type` resolves the
aliases it knows and otherwise compares the string as written against the
lower-cased Polars dtype name, so every Polars type works without being
listed. What is checkable is whether a declared type resolves to *anything*.
That distinction is why the spellings below are asserted to pass: a check that
rejected `utf8` or `Float64` would be worse than the gap it closes.
"""

import subprocess
import sys

import pytest
import yaml

from heldtospec.contracts.models import ContractDefinition, unresolvable_column_types

CONTRACT = {
    "contract": {
        "name": "dataset",
        "version": "0.0.1",
        "owner": {"team": "Data Team"},
        "schema": {
            "columns": [
                {"name": "id", "type": "integer", "nullable": False},
            ]
        },
    }
}


def _write(tmp_path, column_type):
    import copy

    document = copy.deepcopy(CONTRACT)
    document["contract"]["schema"]["columns"][0]["type"] = column_type
    path = tmp_path / "c.yaml"
    path.write_text(yaml.dump(document))
    return path


def _lint(path):
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "contract", "lint", str(path)],
        capture_output=True,
        text=True,
        timeout=300,
    )


def test_an_impossible_type_is_rejected(tmp_path):
    result = _lint(_write(tmp_path, "not_a_type"))

    assert result.returncode == 1, result.stdout + result.stderr
    combined = result.stdout + result.stderr
    assert "not_a_type" in combined
    assert "id" in combined


@pytest.mark.parametrize(
    "spelling", ["integer", "string", "int64", "utf8", "Float64", "boolean", "date"]
)
def test_every_legitimate_spelling_still_passes(tmp_path, spelling):
    """Guard: over-rejecting would be worse than the gap this closes."""
    assert _lint(_write(tmp_path, spelling)).returncode == 0, spelling


@pytest.mark.parametrize(
    "spelling", ["integer", "string", "int64", "utf8", "Float64", "boolean", "date"]
)
def test_the_checker_resolves_those_spellings_directly(spelling):
    contract = ContractDefinition.model_validate(
        {
            "name": "d",
            "version": "0.0.1",
            "schema": {"columns": [{"name": "c", "type": spelling}]},
        }
    )
    assert unresolvable_column_types(contract) == []


def test_the_checker_reports_the_column_and_the_type():
    contract = ContractDefinition.model_validate(
        {
            "name": "d",
            "version": "0.0.1",
            "schema": {"columns": [{"name": "c", "type": "banana"}]},
        }
    )
    assert unresolvable_column_types(contract) == [("c", "banana")]
