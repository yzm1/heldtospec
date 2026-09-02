from unittest.mock import patch

import polars as pl
import pytest

from heldtospec.errors import DataIngestError
from heldtospec.ingest.excel import read_excel
from heldtospec.ingest.loaders import get_loader


def test_read_excel_simple(tmp_path):
    """Test reading a simple excel file (mocked)."""
    mock_df = pl.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})

    with patch("polars.read_excel", return_value=mock_df) as mock_read:
        file_path = tmp_path / "test.xlsx"
        # We don't actually write the file because we mock the read

        lazy_df = read_excel(str(file_path))
        assert isinstance(lazy_df, pl.LazyFrame)

        result = lazy_df.collect()
        assert result.equals(mock_df)

        mock_read.assert_called_once_with(str(file_path))


def test_read_excel_leaves_column_selection_to_core():
    mock_df = pl.DataFrame({"customer_id": [1], "amount": [2]})

    with patch("polars.read_excel", return_value=mock_df):
        result = read_excel("test.xlsx", columns=("customer_id",)).collect()

    assert result.columns == ["customer_id", "amount"]


def test_read_excel_extensions(tmp_path):
    """Test that all excel extensions are registered."""
    mock_df = pl.DataFrame({"a": [1]})

    with patch("polars.read_excel", return_value=mock_df):
        for ext in [".xlsx", ".xls"]:
            file_path = tmp_path / f"test{ext}"

            loader = get_loader(ext)
            assert loader is not None
            lazy_df = loader(str(file_path))
            assert lazy_df.collect().equals(mock_df)


def test_read_excel_missing_dependency():
    """Test that missing dependencies raise DataIngestError."""
    with patch(
        "polars.read_excel", side_effect=ImportError("No module named 'fastexcel'")
    ):
        with pytest.raises(DataIngestError) as excinfo:
            read_excel("test.xlsx")

        assert "Missing dependencies" in str(excinfo.value)
        assert "pip install heldtospec[excel]" in str(excinfo.value)


def test_read_excel_generic_error():
    """Test that generic errors are caught and wrapped."""
    with patch("polars.read_excel", side_effect=Exception("Corrupt file")):
        with pytest.raises(DataIngestError) as excinfo:
            read_excel("test.xlsx")

        assert "Error reading Excel file" in str(excinfo.value)
        assert "Corrupt file" in str(excinfo.value)
