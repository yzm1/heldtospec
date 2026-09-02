"""Pin the scale each proportion metric reports on.

Two scales live in the validity family and the value alone does not say which:
six metrics report a fraction from 0 to 1, six a percentage from 0 to 100, and
several neighbours report a plain count. A threshold written on the wrong scale
is accepted in silence, and one direction fails *open*:

    regex_match: {min: 0.95}   # reads as "at least 95%"

passes on 25% matching, because `regex_match` returns 25.0 and 25.0 >= 0.95.

Nothing here argues one scale is right. The point is that `docs/METRICS.md`
now states which is which, and this is what keeps that table true.
"""

import datetime as dt
import uuid

import polars as pl
import pytest

import heldtospec.metrics  # noqa: F401  (registers the metrics)
from heldtospec.registry import get_all_metadata

V4 = str(uuid.uuid4())
FUTURE = dt.datetime(2090, 1, 1)
PAST = dt.datetime(2000, 1, 1)

# Every case is shaped so exactly three of four values are "good" and one is
# not, which tells the three scales apart in a single reading: 0.75, 75.0, 1.
THREE_GOOD_ONE_BAD = {
    "email_format": (["a@b.com", "c@d.com", "e@f.com", "nope"], {}),
    "url_format": (["https://a.com"] * 3 + ["nope"], {}),
    "uuid_format": ([V4, V4, V4, "nope"], {}),
    "phone_format": (["+14155552671"] * 3 + ["nope"], {}),
    "json_parseable": (['{"a":1}'] * 3 + ["nope"], {}),
    "encoding_check": (["a", "b", "c", "d�"], {}),
    "regex_match": (["ab", "cd", "ef", "99"], {"pattern": r"^[a-z]+$"}),
    "date_format_consistency": (["2024-01-01"] * 3 + ["nope"], {"format": "%Y-%m-%d"}),
    "enum_check": (["a", "a", "a", "z"], {"allowed": ["a"]}),
    "column_null_percentage": (["x", "y", "z", None], {}),
    "type_mismatch_check": (["abc", "def", "ghi", "123"], {}),
    "future_date_check": ([PAST, PAST, PAST, FUTURE], {}),
    "column_uniqueness_percentage": (["a", "b", "c", "c"], {}),
}

# The share that is *valid*, on a 0-1 scale.
FRACTION = {
    "email_format": 0.75,
    "url_format": 0.75,
    "uuid_format": 0.75,
    "phone_format": 0.75,
    "json_parseable": 0.75,
    "encoding_check": 0.75,
}

# The share, on a 0-100 scale. `type_mismatch_check` and
# `column_null_percentage` report the *bad* share, hence 25.
PERCENTAGE = {
    "regex_match": 75.0,
    "date_format_consistency": 75.0,
    "enum_check": 75.0,
    "type_mismatch_check": 25.0,
    "column_null_percentage": 25.0,
    "column_uniqueness_percentage": 75.0,
}

# Not a share at all - a number of offending rows.
COUNT = {"future_date_check": 1}


def _value(name):
    values, kwargs = THREE_GOOD_ONE_BAD[name]
    metric = get_all_metadata()[name].callable
    return metric(pl.LazyFrame({"c": values}), **kwargs).value


@pytest.mark.parametrize("name,expected", sorted(FRACTION.items()))
def test_fraction_scale_metrics(name, expected):
    assert _value(name) == pytest.approx(expected)


@pytest.mark.parametrize("name,expected", sorted(PERCENTAGE.items()))
def test_percentage_scale_metrics(name, expected):
    assert _value(name) == pytest.approx(expected)


@pytest.mark.parametrize("name,expected", sorted(COUNT.items()))
def test_count_metrics(name, expected):
    assert _value(name) == expected


def test_the_two_scales_really_are_different():
    """Guard: the split is the finding, so the test must fail if it closes.

    If the package is ever normalised onto one scale, this fails and the table
    in `docs/METRICS.md` has to be rewritten - which is the point.
    """
    assert _value("email_format") < 1.0 < _value("regex_match")


def test_the_documented_table_agrees_with_the_measured_scales():
    """The table in `docs/METRICS.md` is the user-facing copy of this split.

    Every metric measured above must appear on the row matching what it
    actually returned, and on no other row.
    """
    import pathlib

    text = pathlib.Path(__file__).parents[2].joinpath("docs/METRICS.md").read_text()
    fraction_row = next(ln for ln in text.splitlines() if "Fraction `0.0`-`1.0`" in ln)
    percent_row = next(
        ln for ln in text.splitlines() if "Percentage `0.0`-`100.0`" in ln
    )

    for name in FRACTION:
        assert f"`{name}`" in fraction_row, f"{name} missing from the fraction row"
        assert f"`{name}`" not in percent_row, f"{name} listed on both scales"
    for name in PERCENTAGE:
        assert f"`{name}`" in percent_row, f"{name} missing from the percentage row"
        assert f"`{name}`" not in fraction_row, f"{name} listed on both scales"
