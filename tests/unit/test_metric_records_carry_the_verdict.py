"""One row of results, one record, and the record must agree about the verdict.

`build_metric_records` is the single place that answers "did this row violate
its threshold". Its own docstring says why it is module-level rather than a
property: the tabular writers need the same per-row status as the JSON
envelope, and "two implementations of 'did this row violate' are two
implementations that can disagree". It sits in `api.py`, which is inside the
fingerprinted public boundary -- and no test named it.

The matching is the part that can go silently wrong. A violation is found by
the triple `(metric, column, value)`, and the two sides of that comparison
come from different places: the values in `results` have been through
DataFrame construction, which may coerce a mixed column to UTF-8, while the
violations kept whatever Python object threshold evaluation produced. So `25`
and `"25"` have to be recognised as the same value. When they are not, the
row that failed is reported as `passed` -- a green record for a red result,
which no other test in the suite would catch because the exit code is computed
elsewhere and stays correct.
"""

from __future__ import annotations

import polars as pl
import pytest

from heldtospec.api import build_metric_records


def rows(*records: dict) -> pl.DataFrame:
    return pl.DataFrame(list(records))


class TestTheVerdictReachesTheRecord:
    def test_a_violating_row_is_marked_failed(self):
        frame = rows(
            {"metric": "row_count", "column": None, "value": 5.0},
            {"metric": "null_rate", "column": "id", "value": 0.0},
        )
        violations = [{"metric": "row_count", "column": None, "value": 5.0}]

        statuses = {
            r["metric"]: r["status"] for r in build_metric_records(frame, violations)
        }
        assert statuses == {"row_count": "failed", "null_rate": "passed"}

    def test_the_same_number_spelled_differently_still_matches(self):
        """The documented reason `_comparable_value` exists.

        DataFrame construction can coerce a mixed value column to UTF-8 while
        the violation keeps the float. If these stop matching, the failing row
        is reported as passed.
        """
        frame = rows({"metric": "row_count", "column": None, "value": "25"})

        for spelling in (25, 25.0, "25", "25.0"):
            violations = [{"metric": "row_count", "column": None, "value": spelling}]
            (record,) = build_metric_records(frame, violations)
            assert record["status"] == "failed", f"{spelling!r} failed to match '25'"

    def test_a_boolean_does_not_collide_with_one_or_zero(self):
        """True is not 1.0 -- a passing boolean metric must not inherit a
        violation recorded against a numeric one."""
        frame = rows({"metric": "is_unique", "column": "id", "value": True})
        violations = [{"metric": "is_unique", "column": "id", "value": 1.0}]

        (record,) = build_metric_records(frame, violations)
        assert record["status"] == "passed"

    def test_only_the_violating_column_is_failed(self):
        """The column is part of the key, not decoration."""
        frame = rows(
            {"metric": "null_rate", "column": "a", "value": 0.5},
            {"metric": "null_rate", "column": "b", "value": 0.5},
        )
        violations = [{"metric": "null_rate", "column": "b", "value": 0.5}]

        statuses = {
            r["column"]: r["status"] for r in build_metric_records(frame, violations)
        }
        assert statuses == {"a": "passed", "b": "failed"}


class TestStatusPrecedence:
    """Four statuses, and the order they are decided in is the contract."""

    def test_an_error_outranks_a_violation(self):
        """A metric that could not run did not fail its threshold."""
        frame = rows(
            {"metric": "row_count", "column": None, "value": 1.0, "error": "boom"}
        )
        violations = [{"metric": "row_count", "column": None, "value": 1.0}]

        (record,) = build_metric_records(frame, violations)
        assert record["status"] == "error"
        assert record["error"] == "boom"

    @pytest.mark.parametrize(
        "frame",
        [
            rows({"metric": "row_count", "column": None, "value": "ERROR: nope"}),
            rows({"metric": "row_count_ERROR", "column": None, "value": 1.0}),
        ],
        ids=["value-prefix", "metric-suffix"],
    )
    def test_an_error_is_recognised_by_either_marker(self, frame):
        (record,) = build_metric_records(frame, [])
        assert record["status"] == "error"

    def test_a_null_value_is_skipped_not_passed(self):
        """The project's central failure mode: a metric that produced no
        answer must not be recorded as one that passed."""
        frame = rows({"metric": "row_count", "column": None, "value": None})

        (record,) = build_metric_records(frame, [])
        assert record["status"] == "skipped"

    def test_a_null_value_that_violated_is_still_failed(self):
        """Skipped is what is left when nothing else applies, not a shortcut
        taken before the violation is checked."""
        frame = rows({"metric": "row_count", "column": None, "value": None})
        violations = [{"metric": "row_count", "column": None, "value": None}]

        (record,) = build_metric_records(frame, violations)
        assert record["status"] == "failed"


class TestTheShapeOfARecord:
    def test_there_is_one_record_per_row_in_order(self):
        frame = rows(
            *({"metric": f"m{i}", "column": None, "value": float(i)} for i in range(5))
        )

        records = build_metric_records(frame, [])
        assert [r["metric"] for r in records] == [f"m{i}" for i in range(5)]

    def test_no_rows_gives_no_records(self):
        assert (
            build_metric_records(
                rows({"metric": "m", "column": None, "value": 1.0}).clear(), []
            )
            == []
        )

    def test_details_arrive_as_a_mapping_however_they_were_stored(self):
        """Written to Parquet or CSV, `details` comes back as a JSON string."""
        frame = rows(
            {"metric": "a", "column": None, "value": 1.0, "details": '{"n": 3}'},
            {"metric": "b", "column": None, "value": 1.0, "details": "not json"},
            {"metric": "c", "column": None, "value": 1.0, "details": None},
        )

        details = [r["details"] for r in build_metric_records(frame, [])]
        assert details == [{"n": 3}, {"text": "not json"}, {}]

    def test_unreserved_columns_become_the_slice_identity(self):
        """A sliced run carries its slice keys as ordinary columns, and they
        must reach the record as the slice rather than being dropped."""
        frame = rows(
            {
                "metric": "row_count",
                "column": None,
                "value": 1.0,
                "region": "emea",
                "day": "2026-09-04",
            }
        )

        (record,) = build_metric_records(frame, [])
        assert record["slice"] == {"region": "emea", "day": "2026-09-04"}
        assert "region" not in record

    def test_a_duration_is_always_a_float_even_when_absent(self):
        frame = rows(
            {"metric": "a", "column": None, "value": 1.0, "duration_ms": None},
            {"metric": "b", "column": None, "value": 1.0, "duration_ms": 12.5},
        )

        durations = [r["duration_ms"] for r in build_metric_records(frame, [])]
        assert durations == [0.0, 12.5]
        assert all(isinstance(d, float) for d in durations)


def test_the_envelope_and_the_table_read_the_same_records():
    """The two callers must not compute the verdict a second way.

    `ValidationResult.records` and `output.processing.results_with_status`
    both route through this function; this asserts they still agree rather
    than trusting that they do. The tabular writers exist because a csv
    written from a failing run was once byte-identical to one written from a
    passing run, so the column this checks is the whole point of that path.
    """
    from heldtospec.api import ValidationResult
    from heldtospec.output.processing import results_with_status

    frame = rows(
        {"metric": "row_count", "column": None, "value": 5.0},
        {"metric": "null_rate", "column": "id", "value": 0.9},
    )
    result = ValidationResult.from_pipeline(frame, exit_code=3)
    result.violations = [{"metric": "null_rate", "column": "id", "value": 0.9}]

    from_envelope = {r["metric"]: r["status"] for r in result.records}
    table = results_with_status(result)
    from_table = dict(
        zip(table["metric"].to_list(), table["status"].to_list(), strict=True)
    )

    assert from_envelope == {"row_count": "passed", "null_rate": "failed"}
    assert from_table == from_envelope
