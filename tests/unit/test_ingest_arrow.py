import polars as pl
import pytest

from heldtospec.ingest.arrow import read_arrow
from heldtospec.ingest.loaders import get_loader


def test_read_arrow_simple(tmp_path):
    """Test reading a simple arrow file."""
    data = pl.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})
    file_path = tmp_path / "test.arrow"
    data.write_ipc(file_path)

    lazy_df = read_arrow(str(file_path))
    assert isinstance(lazy_df, pl.LazyFrame)

    result = lazy_df.collect()
    assert result.equals(data)


def test_read_arrow_leaves_column_selection_to_core(tmp_path):
    data = pl.DataFrame({"customer_id": [1], "amount": [2]})
    file_path = tmp_path / "test.arrow"
    data.write_ipc(file_path)

    result = read_arrow(str(file_path), columns=("customer_id",)).collect()

    assert result.columns == ["customer_id", "amount"]


def test_read_arrow_extensions(tmp_path):
    """Test that all arrow extensions are registered."""
    data = pl.DataFrame({"a": [1]})

    for ext in [".arrow", ".feather", ".ipc"]:
        file_path = tmp_path / f"test{ext}"
        data.write_ipc(file_path)

        loader = get_loader(ext)
        assert loader is not None
        lazy_df = loader(str(file_path))
        assert lazy_df.collect().equals(data)


def test_read_arrow_missing_file():
    """Test reading a missing arrow file raises error."""
    # `pytest.raises(Exception)` accepted anything, including a NameError from
    # a typo in the test. All four low-level loaders surface a missing file as
    # FileNotFoundError; the wrapping into DataIngestError happens a layer up,
    # in `load_source`.
    with pytest.raises(FileNotFoundError):
        read_arrow("non_existent_file.arrow").collect()
