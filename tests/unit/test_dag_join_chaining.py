"""Joins must accumulate, whichever alias they key on.

Each join wrote its result back under the *left* alias only, and build_dataset
returned whatever the last join produced. Joins that shared a left alias
chained correctly, but joins keyed on different aliases silently discarded the
earlier result - the returned frame simply lacked the columns the config asked
for, with no warning, and metrics then ran against that different shape.
"""

import polars as pl
import pytest

from heldtospec.config import DataSourceDefinition, FileSource, JoinRule
from heldtospec.dag import build_dataset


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


# --- Config mistakes must not pass silently -------------------------------


def test_duplicate_alias_is_rejected(tmp_path):
    """Two files sharing an alias silently overwrote each other in `frames`.

    One whole source was dropped, and under parallel loading which one survived
    was nondeterministic.
    """
    from heldtospec.errors import ConfigError

    (tmp_path / "a.csv").write_text("id,a_val\n1,A\n", encoding="utf-8")
    (tmp_path / "b.csv").write_text("id,b_val\n1,B\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="duplicate file alias"):
        build_dataset(
            DataSourceDefinition(
                name="t",
                files=[
                    FileSource(alias="dup", path=str(tmp_path / "a.csv")),
                    FileSource(alias="dup", path=str(tmp_path / "b.csv")),
                ],
            )
        )


def test_join_referencing_undefined_alias_is_rejected(three_sources):
    """A typo'd right alias used to be skipped with a warning, even under a
    strict policy - so a configured join silently never ran and the run passed.
    """
    from heldtospec.errors import ConfigError

    with pytest.raises(ConfigError, match="not defined in this dataset"):
        _build(
            three_sources[:2],
            [JoinRule(left="a.id", right="typo.id", how="inner")],
        )


def test_cross_join_executes(three_sources):
    """`how: cross` is allowed by the config schema, so it must work.

    Polars rejects join keys on a cross join, and JoinRule requires left/right,
    so passing them through made every cross join fail at runtime.
    """
    df = _build(three_sources[:2], [JoinRule(left="a.id", right="b.id", how="cross")])
    assert df.height == 4  # 2 x 2 cartesian product
    assert "a_val" in df.columns and "b_val" in df.columns
