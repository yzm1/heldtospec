import json
from unittest.mock import MagicMock, patch

import polars as pl
import pytest

from quivra.output.s3 import S3Output


# Mock ValidationResult
class MockValidationResult:
    def __init__(self, results: pl.DataFrame, metadata: dict = None):
        self.results = results
        self.metadata = metadata
        self.passed = True
        self.violations = []


@pytest.fixture
def mock_fs():
    with patch("fsspec.filesystem") as mock:
        fs_instance = MagicMock()
        mock.return_value = fs_instance
        yield fs_instance


def test_s3_output_json(mock_fs):
    plugin = S3Output()

    # Create test data
    df = pl.DataFrame({"col1": [1, 2], "col2": ["a", "b"]})
    result = MockValidationResult(df, metadata={"user": "test"})

    config = {"path": "s3://test-bucket/results.json", "format": "json"}

    # Mock open context manager
    mock_file = MagicMock()
    mock_fs.open.return_value.__enter__.return_value = mock_file

    plugin.write(result, config)

    # Verify fsspec usage
    mock_fs.open.assert_called_with(
        "s3://test-bucket/results.json", "w", encoding="utf-8", compression=None
    )

    # Verify content written
    args, _ = mock_file.write.call_args
    written_json = json.loads(args[0])

    assert written_json["metadata"]["user"] == "test"
    assert len(written_json["results"]) == 2
    assert written_json["results"][0]["col1"] == 1


def test_s3_output_csv(mock_fs):
    plugin = S3Output()
    df = pl.DataFrame({"col1": [1], "col2": ["a"]})
    result = MockValidationResult(df)

    config = {"path": "s3://test-bucket/results.csv", "format": "csv"}

    mock_file = MagicMock()
    mock_fs.open.return_value.__enter__.return_value = mock_file

    plugin.write(result, config)

    args, _ = mock_file.write.call_args
    content = args[0]
    assert "col1,col2" in content
    assert "1,a" in content


def test_s3_output_compression(mock_fs):
    plugin = S3Output()
    df = pl.DataFrame({"a": [1]})
    result = MockValidationResult(df)

    config = {"path": "s3://bucket/file.json.gz", "compression": "gzip"}

    mock_file = MagicMock()
    mock_fs.open.return_value.__enter__.return_value = mock_file

    plugin.write(result, config)

    # Check compression arg passed to fs.open
    mock_fs.open.assert_called_with(
        "s3://bucket/file.json.gz",
        "w",
        encoding="utf-8",
        compression="gzip",  # Should be passed through
    )
