"""One fact, four renderings, and three of them fail silently.

`ExitCode` is the gate contract: it is what CI branches on, and it is the
only part of this tool most orchestrators ever read. It is written down four
times.

    heldtospec.errors.ExitCode     the enum, and the source of truth
    api._status_for_exit_code      code -> the status string in results
    api._exit_precedence           code -> severity rank, for promotion
    docs/CLI.md                    code -> the meaning users read

Only the first is authoritative. The two maps end in `.get(code, default)`,
so a member added to the enum and to nothing else does not raise: it is
reported as `unexpected_error` with rank 3, which is a plausible-looking
answer and a wrong one. The documentation does not fail at all -- it simply
stops describing the tool, which is the quietest failure of the four and the
one users meet first.

This is the sibling rule in its cheapest form. The enum is parsed for its
members and each rendering is required to cover them; nothing here asserts
what any *particular* code means, because that would be a fifth rendering to
keep in step. The maps are read out of the source with `ast` rather than
called, because calling them cannot distinguish a key that is present from a
key that fell through to the default -- which is the entire failure being
tested for.
"""

from __future__ import annotations

import ast
import pathlib
import re

import pytest

from heldtospec.api import _status_for_exit_code
from heldtospec.errors import ExitCode

REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parents[2]
API_SOURCE = REPOSITORY_ROOT / "src" / "heldtospec" / "api.py"
CLI_DOCUMENTATION = REPOSITORY_ROOT / "docs" / "CLI.md"

MEMBER_NAMES = {member.name for member in ExitCode}


def _mapped_members(function_name: str, dictionary_name: str) -> set[str]:
    """The `ExitCode.X` names used as keys in one function's dict literal.

    Reads the source rather than the runtime value: a dict that is missing a
    key still answers every question, via its default, and that is exactly
    what must not go unnoticed.
    """
    tree = ast.parse(API_SOURCE.read_text())
    for node in ast.walk(tree):
        if not (isinstance(node, ast.FunctionDef) and node.name == function_name):
            continue
        for statement in ast.walk(node):
            if not (
                isinstance(statement, ast.Assign)
                and any(
                    isinstance(target, ast.Name) and target.id == dictionary_name
                    for target in statement.targets
                )
                and isinstance(statement.value, ast.Dict)
            ):
                continue
            names = set()
            for key in statement.value.keys:
                for inner in ast.walk(key):
                    if (
                        isinstance(inner, ast.Attribute)
                        and isinstance(inner.value, ast.Name)
                        and inner.value.id == "ExitCode"
                    ):
                        names.add(inner.attr)
            return names
    raise AssertionError(f"{function_name}'s `{dictionary_name}` dict was not found")


def _documented_codes() -> set[int]:
    """The numeric codes in the exit-code table of `docs/CLI.md`."""
    body = CLI_DOCUMENTATION.read_text()
    start = body.index("## Exit codes")
    table_start = body.index("| Code |", start)
    table = body[table_start : body.index("\n\n", table_start)]
    codes = {int(code) for code in re.findall(r"^\|\s*`(\d+)`\s*\|", table, re.M)}
    assert codes, "the exit-code table in docs/CLI.md was not parsed"
    return codes


def test_the_enum_has_the_members_this_file_assumes():
    """Non-vacuity for everything below: an enum read as empty would satisfy
    every coverage assertion here."""
    assert len(MEMBER_NAMES) >= 10
    assert {"SUCCESS", "THRESHOLD_VIOLATION", "CANCELLED"} <= MEMBER_NAMES


def test_every_exit_code_has_a_status_string():
    """Otherwise a new code is reported as `unexpected_error`, which is a
    real status meaning something else."""
    assert _mapped_members("_status_for_exit_code", "statuses") == MEMBER_NAMES


def test_every_exit_code_has_a_severity_rank():
    """Otherwise a new code silently ranks 3, alongside data and metric
    failures, and `promote_exit_code` resolves against it wrongly in both
    directions."""
    assert _mapped_members("_exit_precedence", "ranks") == MEMBER_NAMES


def test_every_exit_code_is_documented():
    """The quietest of the four failures: nothing breaks, the tool just
    stops describing itself to the people who script against it."""
    assert _documented_codes() == {int(member) for member in ExitCode}


def test_no_two_exit_codes_share_a_status_string():
    """Ranks are deliberately shared -- `DATA_ERROR` and `METRIC_ERROR` both
    rank 3 -- but a status is how a result names itself, so two codes
    collapsing onto one status would make the results frame ambiguous."""
    statuses = [_status_for_exit_code(int(member)) for member in ExitCode]

    assert len(set(statuses)) == len(statuses)


@pytest.mark.parametrize("member", list(ExitCode), ids=lambda m: m.name)
def test_each_status_is_reported_for_its_own_code(member: ExitCode):
    """The map is keyed on `int(ExitCode.X)`; this checks the lookup actually
    answers for the enum member too, since callers pass both."""
    assert _status_for_exit_code(member) == _status_for_exit_code(int(member))


def test_an_unknown_code_is_an_unexpected_error_not_a_success():
    """The fallback's own contract. It has to be wrong in the safe
    direction: an unrecognised code must never read as passing."""
    assert _status_for_exit_code(99) == "unexpected_error"
    assert _status_for_exit_code(99) != _status_for_exit_code(int(ExitCode.SUCCESS))
