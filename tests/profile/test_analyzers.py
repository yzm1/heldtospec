from datetime import date, datetime

import polars as pl

from heldtospec.profile.analyzers.boolean import analyze_boolean
from heldtospec.profile.analyzers.numeric import analyze_numeric
from heldtospec.profile.analyzers.string import analyze_string
from heldtospec.profile.analyzers.temporal import analyze_temporal


def test_analyze_numeric():
    s = pl.Series([1, 2, 3, 4, 5, None, 0, -1])
    stats = analyze_numeric(s)

    assert stats.min == -1.0
    assert stats.max == 5.0
    assert stats.zeros == 1
    assert stats.negatives == 1
    assert stats.mean == 2.0  # (1+2+3+4+5+0-1)/7 = 14/7 = 2


def test_analyze_string():
    s = pl.Series(["a", "bb", "ccc", "a", None])
    stats = analyze_string(s)

    assert stats.min_length == 1
    assert stats.max_length == 3
    assert stats.distinct_count == 3  # a, bb, ccc
    assert stats.top_values["a"] == 2


def test_analyze_string_counts_characters_not_utf8_bytes():
    stats = analyze_string(pl.Series("value", ["é", "🙂"]))
    assert stats.min_length == 1
    assert stats.max_length == 1
    assert stats.avg_length == 1.0


def test_analyze_temporal():
    s = pl.Series([date(2023, 1, 1), date(2023, 1, 2), None])
    stats = analyze_temporal(s)

    assert stats.min == "2023-01-01"
    assert stats.max == "2023-01-02"
    assert stats.range_days == 1.0


def test_analyze_temporal_datetime():
    stats = analyze_temporal(
        pl.Series([datetime(2023, 1, 1, 12), datetime(2023, 1, 3)])
    )

    assert stats.range_days == 1.5


def test_analyze_boolean():
    s = pl.Series([True, False, True, None])
    stats = analyze_boolean(s)

    assert stats.true_count == 2
    assert stats.false_count == 1  # None is dropped in analyze_boolean implementation?
    # Let's check implementation: clean = series.drop_nulls()
    # So yes, false_count is len(clean) - true_count
