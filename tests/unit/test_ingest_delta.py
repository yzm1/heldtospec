import shutil
import sys
import tempfile
from unittest.mock import patch

import polars as pl
import pytest

from heldtospec.config import FileSource
from heldtospec.errors import DataIngestError
from heldtospec.ingest.core import load_source
from heldtospec.ingest.delta import read_delta


@pytest.fixture
def delta_table():
    df = pl.DataFrame({"id": [1, 2, 3], "val": ["a", "b", "c"]})
    tmp_dir = tempfile.mkdtemp(suffix=".delta")
    try:
        df.write_delta(tmp_dir)
        yield tmp_dir
    finally:
        shutil.rmtree(tmp_dir)


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="Delta tables use Unix-style paths on Windows - known deltalake limitation",
)
def test_read_delta(delta_table):
    lf = read_delta(delta_table)
    assert isinstance(lf, pl.LazyFrame)
    df = lf.collect()
    assert df.shape == (3, 2)
    assert df["id"][0] == 1


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="Delta tables use Unix-style paths on Windows - known deltalake limitation",
)
def test_delta_table_directory_loads_through_file_source(delta_table):
    result = load_source(
        FileSource(alias="delta", path=delta_table, cols="All")
    ).collect()

    assert result.to_dicts() == [
        {"id": 1, "val": "a"},
        {"id": 2, "val": "b"},
        {"id": 3, "val": "c"},
    ]


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="Delta tables use Unix-style paths on Windows - known deltalake limitation",
)
def test_read_delta_not_found():
    with pytest.raises(DataIngestError):
        read_delta("non_existent.delta")


def test_remote_delta_uri_is_not_rejected_by_a_local_exists_check():
    expected = pl.LazyFrame({"id": [1]})
    read_delta.cache_clear()

    with (
        patch("heldtospec.ingest.delta.os.path.exists") as exists,
        patch("heldtospec.ingest.delta.pl.scan_delta", return_value=expected) as scan,
    ):
        actual = read_delta("s3://bucket/table.delta")

    exists.assert_not_called()
    scan.assert_called_once_with("s3://bucket/table.delta")
    assert actual is expected
