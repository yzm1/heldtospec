"""What `distinct_count` means when a column has nulls.

It is Polars' `n_unique()`, which counts null as one of the distinct values, so
a column holding 1, 3, 5 and some nulls reports 4 rather than 3. That is a
defensible definition and not one this changes -- but nothing said so, and a
profiler's whole output is numbers a person reads and acts on. Someone
answering "how many distinct customers" off this field gets an off-by-one
exactly when the column is dirty, which is when they were looking.

`insights.py` already compensates and says why in a comment: comparing
`distinct_count` to 1 only ever caught columns with no nulls at all, so five
5s among ninety-five nulls scored 2 and went unflagged though every value
present was identical. Both halves are asserted here, because the reported
number and the warnings derived from it have to stay in step: if the raw count
ever stops including null, the subtraction becomes wrong.
"""

from __future__ import annotations

import polars as pl

from heldtospec.profile.core import profile_table


def _column(frame: pl.DataFrame, name: str):
    profile = profile_table(frame, name="t")
    # `columns` is a mapping of name -> ColumnProfile, not a list.
    assert name in profile.columns, sorted(profile.columns)
    return profile.columns[name]


def test_null_is_counted_as_a_distinct_value():
    """Three real values plus nulls reports four."""
    column = _column(pl.DataFrame({"v": [1, None, 3, None, 5]}), "v")

    assert column.null_count == 2
    assert column.distinct_count == 4, (
        "the documented definition changed; PROFILING.md needs revisiting"
    )


def test_a_column_without_nulls_is_unaffected():
    column = _column(pl.DataFrame({"v": [1, 2, 3]}), "v")
    assert column.distinct_count == 3


def test_subtracting_one_gives_the_distinct_real_values():
    """The arithmetic PROFILING.md now tells readers to do."""
    column = _column(pl.DataFrame({"v": [1, None, 3, None, 5]}), "v")
    assert column.distinct_count - (1 if column.null_count else 0) == 3


def test_a_constant_column_with_nulls_is_still_flagged_constant():
    """The insights compensation, which the raw count would otherwise defeat:
    every value present is identical, and `distinct_count` is 2."""
    column = _column(pl.DataFrame({"v": [5, None, 5, None, 5]}), "v")

    assert column.distinct_count == 2
    assert any("Constant" in warning for warning in column.warnings), column.warnings


def test_a_column_with_nulls_is_not_called_a_candidate_key():
    """A key cannot be null, so the warning requires none -- and the raw count
    alone would have been satisfied here."""
    column = _column(pl.DataFrame({"v": [1, 2, None]}), "v")

    assert not any("candidate key" in w for w in column.warnings), column.warnings


def test_a_genuinely_unique_column_is_still_called_one(tmp_path):
    """The compensation must not suppress the warning where it belongs."""
    column = _column(pl.DataFrame({"v": [1, 2, 3]}), "v")
    assert any("candidate key" in w for w in column.warnings), column.warnings
