"""Metrics that treat nulls differently must say so where a reader looks.

`column_cardinality` counts NULL as a distinct value; its neighbour
`column_uniqueness_percentage` divides by the non-null count. On the same
column -- 8 rows, 2 null, 4 distinct non-null -- they answer 5 and 66.67%,
and both are right by their own definitions.

The registry description is the docstring's first line, and a listing shows
nothing else. `column_uniqueness_percentage` stated its denominator there;
`column_cardinality` left "Includes NULL as a distinct value if present" on
the third line, invisible to anyone comparing the two in `heldtospec plugins
list`. Verified against independent computation rather than against the
docstring, so this pins behaviour and not a claim about it.
"""

import logging

import polars as pl
import pytest

from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.registry import get_metric_metadata

logging.disable(logging.INFO)

#: 8 rows, 2 null, 6 non-null, 4 distinct non-null values.
COLUMN = [1.0, 2.0, 2.0, None, 4.0, None, 5.0, 5.0]


@pytest.fixture(scope="module")
def frame():
    discover_and_load_all_metrics()
    return pl.LazyFrame({"v": COLUMN})


def _value(name, frame):
    return get_metric_metadata(name).callable(frame).value


def test_cardinality_counts_null_as_a_value(frame):
    non_null = [v for v in COLUMN if v is not None]
    assert _value("column_cardinality", frame) == len(set(non_null)) + 1


def test_uniqueness_percentage_divides_by_the_non_null_count(frame):
    non_null = [v for v in COLUMN if v is not None]
    expected = len(set(non_null)) / len(non_null) * 100
    assert _value("column_uniqueness_percentage", frame) == pytest.approx(expected)


def test_the_two_really_do_disagree(frame):
    """Guard: on a column without nulls this comparison would prove nothing."""
    assert any(v is None for v in COLUMN)
    assert _value("column_cardinality", frame) != len(
        {v for v in COLUMN if v is not None}
    )


@pytest.mark.parametrize("name", ["column_cardinality", "column_uniqueness_percentage"])
def test_the_description_a_listing_shows_mentions_nulls(name, frame):
    """The first docstring line is the description, and it is all a list shows."""
    description = get_metric_metadata(name).description
    assert "null" in description.lower(), description
