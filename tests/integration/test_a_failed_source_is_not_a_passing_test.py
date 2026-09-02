"""CI must not see a green suite when a data source never loaded.

With `--degradation-mode allow_partial`, a source that fails to load leaves its
tasks unrun and the pipeline exits 6. The junit report said:

    <testsuite name="heldtospec-validation" tests="2" failures="0" errors="0">
      <testcase classname="heldtospec.row_count" name="row_count"/>
      <testcase classname="heldtospec.DATASOURCE_ERROR" name="DATASOURCE_ERROR"/>

A green suite - and the data-source failure rendered as a *passing* test.

The cause is that junit decided what an error was by sniffing an `"ERROR:"`
prefix on `value`. `_process_metric_result` writes that prefix for a failed
*metric*; a record built anywhere else does not have it. The skipped-task record
carried a populated `error` field the whole time and nothing looked at it.

`api.py` already made the same judgement correctly - `bool(error)` first, prefix
second - so two places in the codebase disagreed about the same record. That
disagreement is the finding; the string prefix is just how it happened.
"""

import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def one_good_one_missing(tmp_path):
    import polars as pl

    good = tmp_path / "good.parquet"
    pl.DataFrame({"v": [1.0, 2.0, 3.0]}).write_parquet(good)

    report = tmp_path / "r.xml"
    envelope = tmp_path / "r.json"
    config = tmp_path / "p.yaml"
    config.write_text(
        f"""sources:
  - {{name: good, files: [{{alias: a, path: {good}}}]}}
  - {{name: missing, files: [{{alias: b, path: {tmp_path / "absent.parquet"}}}]}}
validate:
  - {{name: ok_task, dataset: good, scope: table, checks: [row_count]}}
  - {{name: never_ran, dataset: missing, scope: table, checks: [row_count]}}
outputs:
  - {{type: junit, path: {report}}}
  - {{type: json, path: {envelope}}}
""",
        encoding="utf-8",
    )
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec",
            "-c",
            str(config),
            "--degradation-mode",
            "allow_partial",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert report.exists(), completed.stdout[-2000:]
    return (
        completed.returncode,
        ET.parse(report).getroot(),
        json.loads(envelope.read_text(encoding="utf-8")),
    )


def test_the_premise_a_task_really_did_not_run(one_good_one_missing):
    """If the missing source somehow loaded, everything below is vacuous."""
    exit_code, _, envelope = one_good_one_missing
    assert exit_code == 6
    outcomes = {task["name"]: task["status"] for task in envelope["task_outcomes"]}
    assert outcomes["never_ran"] == "skipped"
    assert outcomes["ok_task"] == "success"


def test_the_suite_is_not_green(one_good_one_missing):
    _, root, _ = one_good_one_missing
    suite = root.find("testsuite")
    assert int(suite.get("errors")) >= 1, (
        "junit reported no errors for a run whose data source failed to load"
    )


def test_the_failure_is_attached_to_its_testcase(one_good_one_missing):
    """`errors="1"` on the suite is not enough - a CI interface shows which
    test failed, and an error with no testcase to hang on is invisible."""
    _, root, _ = one_good_one_missing
    errored = [
        case.get("classname")
        for case in root.iter("testcase")
        if case.find("error") is not None
    ]
    assert any("DATASOURCE_ERROR" in name for name in errored), errored


def test_the_healthy_task_is_still_reported_as_passing(one_good_one_missing):
    """Over-correction would be its own defect: the task that did run and did
    pass must not be marked failed."""
    _, root, _ = one_good_one_missing
    healthy = [
        case
        for case in root.iter("testcase")
        if "row_count" in (case.get("classname") or "")
        and "DATASOURCE" not in (case.get("classname") or "")
    ]
    assert healthy, "the passing task lost its testcase"
    assert all(
        case.find("error") is None and case.find("failure") is None for case in healthy
    )


def test_the_two_error_judgements_agree(one_good_one_missing):
    """`is_error_record` (exit codes, task status) and `api.py` (the public
    envelope) both classify result rows. They disagreed about this record: one
    read `error`, the other sniffed a string prefix."""
    sys.path.insert(0, str(REPO_ROOT / "src"))
    from heldtospec.evaluator import is_error_record

    record = {"metric": "DATASOURCE_ERROR", "value": "boom", "error": "boom"}
    assert is_error_record(record) is True

    ordinary = {"metric": "row_count", "value": 3.0, "error": None}
    assert is_error_record(ordinary) is False
