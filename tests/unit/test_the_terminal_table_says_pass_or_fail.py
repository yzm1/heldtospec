"""The verdict a person reads in the terminal.

`StdoutOutput` renders the results frame as a Rich table and turns the
`passed` column into `PASS` or `FAIL`. For anyone running HeldToSpec by hand
that rendering *is* the answer -- the exit code is a number they may not look
at, and the table is what they read.

A mutation baseline on `output/plugins.py` killed 23 of 42, the lowest score
of any module measured here, and the largest cluster sat in this rendering.
Every one of the survivors changes what the table claims:

  * `idx == passed_col_idx and val is not None` becoming `or` colourises every
    column, so a *string* column containing "true" is reported as a passing
    check;
  * `val is True or str(val).lower() == "true"` becoming `and` stops the
    string form matching, and the string form is not hypothetical -- a frame
    round-tripped through csv or parquet carries `"true"`, not `True`;
  * `str(val).lower() == "false"` becoming `!=` renders every value that is
    not the word "false" as **FAIL**, including a passing row.

The last is the one worth dwelling on. It turns a green run red in the only
place a human is looking, and nothing else in the suite would notice: the
exit code, the JSON envelope and the written artifacts are all produced
elsewhere and stay correct.

Row truncation is here for the same reason. `i >= max_rows` becoming `>`
prints one row more than asked; that sounds cosmetic until it is the row a
reader counts on being suppressed, and the `...` marker is what tells them
anything was suppressed at all.
"""

from __future__ import annotations

import polars as pl
import pytest

from heldtospec.api import ValidationResult
from heldtospec.output.plugins import StdoutOutput


def render(frame: pl.DataFrame, capsys, **config) -> str:
    StdoutOutput().write(ValidationResult(results=frame), config)
    return capsys.readouterr().out


def frame_with_passed(values: list) -> pl.DataFrame:
    return pl.DataFrame(
        {"metric": [f"m{i}" for i in range(len(values))], "passed": values},
        strict=False,
    )


class TestTheVerdictColumn:
    def test_a_true_boolean_reads_as_pass(self, capsys):
        assert "PASS" in render(frame_with_passed([True]), capsys)

    def test_a_false_boolean_reads_as_fail(self, capsys):
        assert "FAIL" in render(frame_with_passed([False]), capsys)

    def test_the_string_form_reads_the_same_way(self, capsys):
        """A frame round-tripped through csv or parquet carries the word, not
        the boolean, and the code handles both on purpose."""
        output = render(frame_with_passed(["true", "false"]), capsys)

        assert "PASS" in output, output
        assert "FAIL" in output, output

    def test_a_passing_row_is_not_reported_as_failing(self, capsys):
        """`str(val).lower() == "false"` becoming `!=` renders everything that
        is not the word "false" as FAIL -- a green run shown red, in the only
        place a person is looking."""
        output = render(frame_with_passed([True]), capsys)

        assert "FAIL" not in output, output

    def test_a_value_that_is_neither_is_shown_as_itself(self, capsys):
        """Not every `passed` value is a boolean. One that is neither must be
        printed, not forced into a verdict it does not carry."""
        output = render(frame_with_passed(["n/a"]), capsys)

        assert "n/a" in output, output
        assert "FAIL" not in output, output
        assert "PASS" not in output, output

    def test_a_missing_verdict_is_blank_rather_than_failing(self, capsys):
        output = render(frame_with_passed([None]), capsys)

        assert "FAIL" not in output, output
        assert "PASS" not in output, output


class TestOnlyTheVerdictColumnIsAVerdict:
    def test_another_column_holding_true_is_not_colourised(self, capsys):
        """`idx == passed_col_idx and ...` becoming `or` treats every column
        as the verdict, so a data column containing the word "true" is
        reported as a passing check."""
        frame = pl.DataFrame(
            {"metric": ["m0"], "value": ["true"], "passed": [False]},
            strict=False,
        )

        output = render(frame, capsys)

        assert "FAIL" in output, output
        assert "PASS" not in output, output
        assert "true" in output, output


class TestRowTruncation:
    def test_exactly_the_requested_number_of_rows_is_shown(self, capsys):
        """`i >= max_rows` becoming `>` prints one row more than asked."""
        frame = pl.DataFrame({"metric": [f"m{i}" for i in range(5)]})

        output = render(frame, capsys, max_rows=2)

        assert "m0" in output and "m1" in output
        assert "m2" not in output, f"a third row was printed with max_rows=2:\n{output}"

    def test_the_marker_says_something_was_suppressed(self, capsys):
        """Without it the table looks complete, and a reader counts rows that
        are not all there."""
        frame = pl.DataFrame({"metric": [f"m{i}" for i in range(5)]})

        assert "..." in render(frame, capsys, max_rows=2)

    def test_a_frame_within_the_limit_is_shown_whole_and_unmarked(self, capsys):
        """The control, so "truncated" is about the limit rather than always."""
        frame = pl.DataFrame({"metric": ["m0", "m1"]})

        output = render(frame, capsys, max_rows=10)

        assert "m0" in output and "m1" in output
        assert "..." not in output, output


@pytest.mark.parametrize("value", [True, False, "true", "false", None])
def test_the_row_is_always_rendered_whatever_the_verdict(value, capsys):
    """Whatever the branch decides, the metric name still reaches the reader.

    Without this, a rendering that dropped the row entirely would satisfy
    several assertions above by omission.
    """
    assert "m0" in render(frame_with_passed([value]), capsys)
