"""Joins must accumulate, whichever alias they key on.

Each join wrote its result back under the *left* alias only, and build_dataset
returned whatever the last join produced. Joins that shared a left alias
chained correctly, but joins keyed on different aliases silently discarded the
earlier result - the returned frame simply lacked the columns the config asked
for, with no warning, and metrics then ran against that different shape.
"""

import polars as pl
import pytest

from quivra.config import DataSourceDefinition, FileSource, JoinRule
from quivra.dag import build_dataset


@pytest.fixture
def three_sources(tmp_path):
    (tmp_path / "a.csv").write_text("id,a_val\n1,A1\n2,A2\n", encoding="utf-8")
    (tmp_path / "b.csv").write_text("id,b_val\n1,B1\n2,B2\n", encoding="utf-8")
    (tmp_path / "c.csv").write_text("id,c_val\n1,C1\n2,C2\n", encoding="utf-8")
    return [
        FileSource(alias="a", path=str(tmp_path / "a.csv")),
        FileSource(alias="b", path=str(tmp_path / "b.csv")),
        FileSource(alias="c", path=str(tmp_path / "c.csv")),
    ]


def _build(files, joins):
    return build_dataset(
        DataSourceDefinition(name="t", files=files, join=joins)
    ).collect()


def test_shared_left_alias_chains(three_sources):
    """a<->b then a<->c - the pattern the docs show."""
    df = _build(
        three_sources,
        [
            JoinRule(left="a.id", right="b.id", how="inner"),
            JoinRule(left="a.id", right="c.id", how="inner"),
        ],
    )
    assert set(df.columns) >= {"id", "a_val", "b_val", "c_val"}
    assert df.height == 2


def test_different_left_alias_does_not_lose_earlier_join(three_sources):
    """a<->b then c<->b - previously returned only c⋈b, dropping a_val."""
    df = _build(
        three_sources,
        [
            JoinRule(left="a.id", right="b.id", how="inner"),
            JoinRule(left="c.id", right="b.id", how="inner"),
        ],
    )
    assert "a_val" in df.columns, "the first join's result must not be discarded"
    assert set(df.columns) >= {"id", "a_val", "b_val", "c_val"}


def test_single_join_unaffected(three_sources):
    df = _build(three_sources[:2], [JoinRule(left="a.id", right="b.id", how="inner")])
    assert set(df.columns) == {"id", "a_val", "b_val"}
    assert df.height == 2


def test_no_joins_returns_first_source(three_sources):
    df = _build(three_sources[:1], [])
    assert set(df.columns) == {"id", "a_val"}


def test_left_join_keeps_unmatched_rows(tmp_path):
    (tmp_path / "l.csv").write_text("id,l\n1,x\n2,y\n", encoding="utf-8")
    (tmp_path / "r.csv").write_text("id,r\n1,z\n", encoding="utf-8")
    df = _build(
        [
            FileSource(alias="l", path=str(tmp_path / "l.csv")),
            FileSource(alias="r", path=str(tmp_path / "r.csv")),
        ],
        [JoinRule(left="l.id", right="r.id", how="left")],
    )
    assert df.height == 2
    assert df.filter(pl.col("r").is_null()).height == 1
