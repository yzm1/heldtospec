# tests/e2e/test_remote_sources.py

import json
from unittest.mock import MagicMock, patch

import polars as pl
import pytest

from heldtospec.config import FileSource
from heldtospec.errors import RemoteSourceError
from heldtospec.ingest import load_source


@pytest.fixture
def mock_fsspec_open():
    with patch("fsspec.open") as mock:
        yield mock


@pytest.fixture
def mock_pl_scan_csv():
    with patch("polars.scan_csv") as mock:
        yield mock


@pytest.fixture
def mock_pl_scan_parquet():
    with patch("polars.scan_parquet") as mock:
        yield mock


def test_load_source_s3_json(mock_fsspec_open):
    """Test loading JSON from S3 using mocked fsspec."""
    # Setup mock
    json_content = json.dumps([{"col1": 1, "col2": "a"}, {"col1": 2, "col2": "b"}])

    # Mock the context manager returned by fsspec.open
    mock_file = MagicMock()
    mock_file.read.return_value = json_content
    mock_fsspec_open.return_value.__enter__.return_value = mock_file

    source = FileSource(alias="s3_json", path="s3://bucket/data.json")

    # Execute
    lf = load_source(source)

    # Verify
    assert isinstance(lf, pl.LazyFrame)
    df = lf.collect()
    assert df.height == 2
    assert df["col1"].to_list() == [1, 2]

    # Verify fsspec.open was called correctly.
    # heldtospec.ingest.json routes remote reads through ManagedFsspecFile, which
    # calls fsspec.open(path, mode=..., **kwargs) with mode as a keyword arg.
    mock_fsspec_open.assert_called_with(
        "s3://bucket/data.json", mode="r", encoding="utf-8"
    )


def test_load_source_s3_csv(mock_pl_scan_csv):
    """Test loading CSV from S3 using mocked polars.scan_csv."""
    # Setup mock
    mock_df = pl.LazyFrame({"col1": [1, 2], "col2": ["a", "b"]})
    mock_pl_scan_csv.return_value = mock_df

    source = FileSource(alias="s3_csv", path="s3://bucket/data.csv")

    # Execute
    lf = load_source(source)

    # Verify
    assert isinstance(lf, pl.LazyFrame)
    # We can't easily check content if we mock scan_csv to return a LazyFrame
    # that isn't connected to real data, but we can check the mock call.

    # Verify scan_csv was called with the S3 path as the first argument
    args, _ = mock_pl_scan_csv.call_args
    assert args[0] == "s3://bucket/data.csv"


def test_load_source_s3_parquet(mock_pl_scan_parquet):
    """Test loading Parquet from S3 using mocked polars.scan_parquet."""
    # Setup mock
    mock_df = pl.LazyFrame({"col1": [1, 2], "col2": ["a", "b"]})
    mock_pl_scan_parquet.return_value = mock_df

    source = FileSource(alias="s3_parquet", path="s3://bucket/data.parquet")

    # Execute
    load_source(source)

    # Verify
    mock_pl_scan_parquet.assert_called_with("s3://bucket/data.parquet")


def test_load_source_s3_json_error(mock_fsspec_open):
    """Test error handling when S3 JSON load fails."""
    # Setup mock to raise exception
    mock_fsspec_open.side_effect = Exception("403 Forbidden")

    source = FileSource(alias="s3_error", path="s3://bucket/secret.json")

    # Execute & Verify
    with pytest.raises(RemoteSourceError) as exc_info:
        load_source(source)

    assert "403" in str(exc_info.value)
    assert "Authentication error" in str(exc_info.value)
