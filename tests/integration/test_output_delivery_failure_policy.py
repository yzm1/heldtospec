"""A configured output that cannot write must be reported, and `required` must
decide whether it fails the run.

`docs/CUSTOM_OUTPUTS.md` states the contract exactly:

    An optional output failure leaves the overall `exit_code` unchanged. A
    failed `required: true` output promotes the overall exit to plugin error
    (`7`) [...] In both cases, `validation_exit_code` and [...]
    `validation_status` preserve the already-computed data-quality decision.

All of it holds. This file exists because nothing checked it *end to end*:
`tests/unit/test_actions.py` covers `required` thoroughly, but with synthetic
actions built in the test. That is the gap finding 444 describes - a contract
exercised only against stand-ins, where the real plugins could drift out from
under it unnoticed.

The failure is provoked with a destination whose parent is a *file*
(`d.parquet/nope/r.xml`, "Not a directory"), not an unwritable directory. The
first attempt used `chmod 500`; the tests run as root, which bypasses directory
permissions, so every write succeeded and exit 0 was correct. A premise that
does not hold makes every assertion after it meaningless.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

#: Outputs that deliver somewhere other than the local filesystem, so an
#: unwritable path is not the way to make them fail. The same set the two
#: sibling sweeps in `tests/unit/` exclude, for the same reason.
NOT_FILE_BACKED = {"email", "s3", "slack", "teams", "webhook"}

#: How the operating system says a path under a regular file cannot be made.
#: Windows has no "Not a directory": creating the parent fails with WinError
#: 183 and opening the file directly with "No such file or directory".
PATH_UNDER_A_FILE = (
    ("cannot create a file when that file already exists", "no such file or directory")
    if sys.platform == "win32"
    else ("not a directory",)
)


def _file_outputs() -> list[str]:
    """Every bundled output that writes a file, asked of the registry.

    This was the literal list `["json", "csv", "parquet", "junit"]`, described
    in a comment as "every bundled output that writes a file by `path`". It
    was not: `prometheus` and `stdout` write files too. `prometheus` turned
    out to be the one bundled output for which `required: true` did nothing --
    it logged the failure and returned normally, so a monitoring file that
    could not be written left the run reporting success.

    Derived, so the next output added is covered by the policy tests below on
    the day it registers rather than when somebody remembers this list.
    """
    from heldtospec.output.registry import output_registry

    output_registry.load_plugins()
    return sorted(set(output_registry.list_available()) - NOT_FILE_BACKED)


FILE_OUTPUTS = _file_outputs()


def test_the_exclusions_still_name_real_outputs():
    """A stale exclusion silently shrinks every sweep below it."""
    from heldtospec.output.registry import output_registry

    output_registry.load_plugins()
    available = set(output_registry.list_available())

    assert available >= NOT_FILE_BACKED, sorted(NOT_FILE_BACKED - available)
    assert len(FILE_OUTPUTS) >= 6, FILE_OUTPUTS


@pytest.fixture
def data(tmp_path):
    import polars as pl

    path = tmp_path / "d.parquet"
    pl.DataFrame({"v": [1.0, 2.0]}).write_parquet(path)
    return path


def _unwritable(data):
    """A path that cannot be created for any user, root included."""
    return data / "nope" / "r.out"


def _run(tmp_path, data, outputs):
    config = tmp_path / "c.yaml"
    config.write_text(
        f"sources: [{{name: s, files: [{{alias: a, path: {data}}}]}}]\n"
        "validate: [{name: t, dataset: s, scope: table, checks: [row_count]}]\n"
        f"outputs:\n{outputs}\n",
        encoding="utf-8",
    )
    completed = subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", str(config)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    return completed.returncode, completed.stdout + completed.stderr


@pytest.mark.parametrize("output_type", FILE_OUTPUTS)
def test_the_destination_really_is_unwritable(output_type, tmp_path, data):
    """The premise, stated first because the root-permissions version of this
    test passed while writing every file successfully."""
    target = _unwritable(data)
    _, output = _run(tmp_path, data, f"  - {{type: {output_type}, path: {target}}}")
    assert not target.exists()
    assert any(m in output.lower() for m in PATH_UNDER_A_FILE), output[-800:]


@pytest.mark.parametrize("output_type", FILE_OUTPUTS)
def test_an_optional_failure_leaves_the_exit_code_alone(output_type, tmp_path, data):
    exit_code, _ = _run(
        tmp_path, data, f"  - {{type: {output_type}, path: {_unwritable(data)}}}"
    )
    assert exit_code == 0


@pytest.mark.parametrize("output_type", FILE_OUTPUTS)
def test_a_required_failure_becomes_a_plugin_error(output_type, tmp_path, data):
    exit_code, _ = _run(
        tmp_path,
        data,
        f"  - {{type: {output_type}, path: {_unwritable(data)}, required: true}}",
    )
    assert exit_code == 7, (
        f"a required {output_type} output failed and the run exited {exit_code}"
    )


def test_the_failure_is_recorded_where_a_consumer_can_see_it(tmp_path, data):
    """The failing output is declared *first* so a later, working output can
    carry the record. An output cannot report its own outcome inside itself -
    the file is already written by then - which is why the order matters and is
    not a defect."""
    report = tmp_path / "envelope.json"
    exit_code, _ = _run(
        tmp_path,
        data,
        f"  - {{type: junit, path: {_unwritable(data)}}}\n"
        f"  - {{type: json, path: {report}}}",
    )
    assert exit_code == 0
    envelope = json.loads(report.read_text(encoding="utf-8"))
    outcomes = {o["name"]: o for o in envelope["action_outcomes"]}
    failed = outcomes.get("configured_output:junit")
    assert failed and failed["status"] == "failure", outcomes
    assert failed["error"]


def test_the_data_quality_verdict_survives_a_required_failure(tmp_path, data):
    """The distinction the `validation_exit_code` split exists for: the data was
    fine, and only delivery broke. Collapsing the two would tell a CI job the
    data is bad when it is not."""
    report = tmp_path / "envelope.json"
    exit_code, _ = _run(
        tmp_path,
        data,
        f"  - {{type: junit, path: {_unwritable(data)}, required: true}}\n"
        f"  - {{type: json, path: {report}}}",
    )
    assert exit_code == 7
    envelope = json.loads(report.read_text(encoding="utf-8"))
    assert envelope["exit_code"] == 7
    assert envelope["validation_exit_code"] == 0
    assert envelope["validation_status"] == "success"


@pytest.mark.parametrize("output_type", FILE_OUTPUTS)
def test_a_writable_destination_still_works(output_type, tmp_path, data):
    """Over-correction guard: the ordinary case must be untouched."""
    target = tmp_path / f"ok.{output_type}"
    exit_code, _ = _run(tmp_path, data, f"  - {{type: {output_type}, path: {target}}}")
    assert exit_code == 0
    assert target.exists()
