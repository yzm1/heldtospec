import polars as pl
import pytest

from heldtospec.ingest.loaders import get_loader
from heldtospec.ingest.tsv import read_tsv


def test_read_tsv_simple(tmp_path):
    """Test reading a simple tsv file."""
    content = "a\tb\n1\tx\n2\ty\n3\tz\n"
    file_path = tmp_path / "test.tsv"
    file_path.write_text(content)

    lazy_df = read_tsv(str(file_path))
    assert isinstance(lazy_df, pl.LazyFrame)

    result = lazy_df.collect()
    expected = pl.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})
    assert result.equals(expected)


def test_read_tsv_extensions(tmp_path):
    """Test that all tsv extensions are registered."""
    content = "a\tb\n1\tx\n"
    expected = pl.DataFrame({"a": [1], "b": ["x"]})

    for ext in [".tsv", ".tab"]:
        file_path = tmp_path / f"test{ext}"
        file_path.write_text(content)

        loader = get_loader(ext)
        assert loader is not None
        lazy_df = loader(str(file_path))
        assert lazy_df.collect().equals(expected)


def test_read_tsv_missing_file():
    """Test reading a missing tsv file raises error."""
    # `pytest.raises(Exception)` accepted anything, including a NameError from
    # a typo in the test. All four low-level loaders surface a missing file as
    # FileNotFoundError; the wrapping into DataIngestError happens a layer up,
    # in `load_source`.
    with pytest.raises(FileNotFoundError):
        read_tsv("non_existent_file.tsv").collect()
