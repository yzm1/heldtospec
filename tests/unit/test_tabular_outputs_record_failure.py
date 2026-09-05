"""A written result must be able to say the run failed.

`result.results` carries what each metric measured and nothing about whether it
satisfied its threshold, and the tabular writers serialised exactly that. So a
csv written from a failing run was byte-identical to one written from a passing
run apart from timing jitter:

    failing: quarter_match,main,regex_match,code,25.0,...,each_column,3.381
    passing: quarter_match,main,regex_match,code,25.0,...,each_column,2.924

junit and json could both express the failure - json's `records` carry
`"status": "failed"` for these very rows - so the information existed and never
reached csv, parquet, stdout, the webhook body or the S3 object. Those are the
artifacts consumed away from the console, where the violation log that does
report it is not present.
"""

from contextlib import suppress

import polars as pl
import pytest

from heldtospec.api import ValidationResult
from heldtospec.errors import ExitCode
from heldtospec.output.processing import results_with_status

FRAME = pl.DataFrame(
    {
        "task_name": ["t", "t"],
        "dataset": ["main", "main"],
        "metric": ["regex_match", "column_null_percentage"],
        "column": ["code", "code"],
        "value": [25.0, 0.0],
        "scope": ["each_column", "each_column"],
        "duration_ms": [1.0, 1.0],
    }
)

VIOLATION = {
    "metric": "regex_match",
    "column": "code",
    "value": 25.0,
    "threshold_type": "min",
    "threshold": 95.0,
}


def _result(violations):
    return ValidationResult(
        results=FRAME,
        violations=list(violations),
        exit_code=ExitCode.THRESHOLD_VIOLATION if violations else ExitCode.SUCCESS,
    )


def test_a_violating_row_is_labelled_failed():
    labelled = results_with_status(_result([VIOLATION]))
    by_metric = dict(zip(labelled["metric"], labelled["status"], strict=True))

    assert by_metric["regex_match"] == "failed"
    # Guard: the labelling must be per row, not a run-wide verdict smeared
    # across every row of a failing run.
    assert by_metric["column_null_percentage"] == "passed"


def test_a_clean_run_labels_every_row_passed():
    labelled = results_with_status(_result([]))
    assert set(labelled["status"]) == {"passed"}


def test_the_two_runs_are_distinguishable():
    """The finding itself: these files used to be identical."""
    failing = results_with_status(_result([VIOLATION]))
    passing = results_with_status(_result([]))
    assert failing.write_csv() != passing.write_csv()


def test_the_original_columns_are_untouched():
    """`status` is appended, so a consumer reading the old columns still works."""
    labelled = results_with_status(_result([VIOLATION]))
    assert labelled.columns == [*FRAME.columns, "status"]
    assert labelled.drop("status").equals(FRAME)


def test_it_agrees_with_the_status_json_reports():
    """One rule, not two: the label must match `ValidationResult.records`."""
    result = _result([VIOLATION])
    assert list(results_with_status(result)["status"]) == [
        record["status"] for record in result.records
    ]


def test_an_empty_frame_is_returned_unchanged():
    empty = ValidationResult(
        results=pl.DataFrame(),
        violations=[],
        exit_code=ExitCode.SUCCESS,
    )
    assert results_with_status(empty).is_empty()


def test_labelling_twice_does_not_add_a_second_column():
    once = results_with_status(_result([VIOLATION]))
    twice = results_with_status(
        ValidationResult(
            results=once,
            violations=[VIOLATION],
            exit_code=ExitCode.THRESHOLD_VIOLATION,
        )
    )
    assert twice.columns == once.columns


# Each writer needs enough config to get as far as reading the frame; the
# webhook rejects a missing url before it looks at the results at all.
MINIMAL_CONFIG = {
    "csv": {},
    "parquet": {},
    "webhook": {"url": "http://127.0.0.1:1/unused", "timeout": 0.01},
}

#: `stdout` is deliberately absent: it renders a fixed-width terminal table
#: where an extra column is taken out of the others' width, and it already
#: reports a violation through an ERROR line and the exit code.
NOT_LABELLED = {"stdout"}


@pytest.mark.parametrize("target", sorted(MINIMAL_CONFIG))
def test_every_tabular_writer_asks_for_the_labelled_frame(target, monkeypatch):
    """Derive-don't-list: the writers must go through the shared helper.

    Named individually because a writer added later that reaches for
    `result.results` directly would reintroduce exactly this defect.
    """
    import heldtospec.output.plugins as plugins

    seen = []

    def spy(result):
        seen.append(target)
        return results_with_status(result)

    monkeypatch.setattr(plugins, "results_with_status", spy)
    from heldtospec.output import output_registry

    writer_cls = output_registry.get(target)
    assert writer_cls is not None, f"{target} is not registered"
    with suppress(Exception):
        writer_cls().write(_result([VIOLATION]), MINIMAL_CONFIG[target])
    assert seen == [target], f"{target} did not go through results_with_status"


@pytest.mark.parametrize("target", sorted(NOT_LABELLED))
def test_the_console_table_is_left_plain(target, monkeypatch):
    """The exclusion must be deliberate, not a writer that was forgotten.

    If `stdout` is ever routed through the helper, this fails and the choice
    gets made again on purpose.
    """
    import heldtospec.output.plugins as plugins

    seen = []
    monkeypatch.setattr(
        plugins, "results_with_status", lambda result: seen.append(target)
    )
    from heldtospec.output import output_registry

    writer_cls = output_registry.get(target)
    with suppress(Exception):
        # Writing may fail on its own terms; what matters is the frame it asked for.
        writer_cls().write(_result([VIOLATION]), {})
    assert seen == []


def test_a_frame_that_already_has_a_status_column_is_left_alone():
    """The other half of the early return, and the one that would raise.

    `results_with_status` returns the frame untouched when it is empty *or*
    already carries a `status` column, and only the empty half was covered.
    A frame arriving with its own status is not hypothetical: this function
    runs on the way into several writers, and a result that has been through
    one of them already has the column. Falling past the guard adds a second
    column of the same name, which polars refuses -- so the failure is not a
    wrong label but a `DuplicateError` from inside an output writer.
    """
    labelled = pl.DataFrame(
        {"metric": ["row_count"], "value": [1.0], "status": ["FAIL"]}
    )

    returned = results_with_status(
        ValidationResult(results=labelled, violations=[], exit_code=ExitCode.SUCCESS)
    )

    assert returned.columns == ["metric", "value", "status"]
    assert returned["status"].to_list() == ["FAIL"], (
        "the existing label is kept, not recomputed from the violations"
    )


def test_the_guard_is_about_the_column_not_the_values_in_it():
    """Any status column stops the relabelling, whatever it holds -- so an
    empty one is still respected rather than quietly filled in."""
    labelled = pl.DataFrame(
        {"metric": ["row_count"], "value": [1.0], "status": [None]},
        schema={"metric": pl.Utf8, "value": pl.Float64, "status": pl.Utf8},
    )

    returned = results_with_status(
        ValidationResult(results=labelled, violations=[], exit_code=ExitCode.SUCCESS)
    )

    assert returned["status"].to_list() == [None]
