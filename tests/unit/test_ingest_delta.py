import shutil
import sys
import tempfile

import polars as pl
import pytest

from quivra.errors import DataIngestError
from quivra.ingest.delta import read_delta


@pytest.fixture
def delta_table():
    df = pl.DataFrame({"id": [1, 2, 3], "val": ["a", "b", "c"]})
    tmp_dir = tempfile.mkdtemp(suffix=".delta")
    try:
        df.write_delta(tmp_dir)
        yield tmp_dir
    finally:
        shutil.rmtree(tmp_dir)


@pytest.mark.skipif(sys.platform == "win32", reason="Delta tables use Unix-style paths on Windows - known deltalake limitation")
def test_read_delta(delta_table):
    lf = read_delta(delta_table)
    assert isinstance(lf, pl.LazyFrame)
    df = lf.collect()
    assert df.shape == (3, 2)
    assert df["id"][0] == 1


@pytest.mark.skipif(sys.platform == "win32", reason="Delta tables use Unix-style paths on Windows - known deltalake limitation")
def test_read_delta_not_found():
    with pytest.raises(DataIngestError):
        read_delta("non_existent.delta")
