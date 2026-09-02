"""A malformed contract must say what is wrong with it, in its own terms.

`ConfigError(f"...: {e}")` interpolated the raw pydantic `ValidationError`, so
a contract missing one field read as

    Contract validation failed in c.yaml: 3 validation errors for ContractFile
    contract.checks.0.name
      Field required
        For further information visit https://errors.pydantic.dev/2.13/v/missing

-- an error count, the model's class name, and a link to pydantic's website.
The same leak was fixed for scope options. Contracts are the other place a
user hand-writes a nested document and gets it slightly wrong, and the two
should read alike.

This also pins the shape of `checks:` entries, which is how the additive-only
policy documented in CONTRACTS.md comes about: an entry takes `name`, `expr`
and `metric` and nothing else, so a parameterised metric such as
`no_extra_columns` cannot be given its `allowed_columns` list.
"""

from __future__ import annotations

import textwrap

import pytest

from heldtospec.contracts.parser import load_contract
from heldtospec.errors import ConfigError

MINIMAL = """
contract:
  name: d
  version: 0.0.1
  schema:
    columns:
      - name: id
        type: integer
"""


def _error(body: str, tmp_path) -> str:
    path = tmp_path / "c.yaml"
    path.write_text(textwrap.dedent(body))
    with pytest.raises(ConfigError) as caught:
        load_contract(str(path))
    return str(caught.value)


def test_a_valid_contract_parses(tmp_path):
    path = tmp_path / "ok.yaml"
    path.write_text(textwrap.dedent(MINIMAL))
    assert load_contract(str(path)).contract.name == "d"


def test_a_missing_field_is_named_without_pydantic_noise(tmp_path):
    message = _error(
        MINIMAL + "    checks:\n      - metric: row_count\n".replace("    ", "  "),
        tmp_path,
    )

    assert "name: Field required" in message, message
    for noise in ("validation errors for", "errors.pydantic.dev", "[type="):
        assert noise not in message, f"pydantic internals leaked: {message}"


def test_the_file_is_named(tmp_path):
    message = _error(MINIMAL + "  checks:\n    - metric: row_count\n", tmp_path)
    assert "c.yaml" in message


def test_a_check_takes_no_parameters_or_thresholds(tmp_path):
    """The limitation behind the additive-only policy in CONTRACTS.md.

    If `checks:` ever grows these, a closed contract becomes expressible and
    that document needs revisiting -- this is what says so.
    """
    message = _error(
        MINIMAL + "  checks:\n"
        "    - name: no_extras\n"
        "      metric: no_extra_columns\n"
        "      parameters: {allowed_columns: [id]}\n"
        "      thresholds: {max: 0}\n",
        tmp_path,
    )

    assert "parameters: Extra inputs are not permitted" in message, message
    assert "thresholds: Extra inputs are not permitted" in message, message


def test_several_problems_are_all_reported(tmp_path):
    """One round trip should be enough to fix the file."""
    message = _error(
        MINIMAL + "  checks:\n"
        "    - metric: no_extra_columns\n"
        "      parameters: {allowed_columns: [id]}\n",
        tmp_path,
    )

    assert message.count(";") >= 1, message
    assert "name: Field required" in message
    assert "parameters: Extra inputs are not permitted" in message
