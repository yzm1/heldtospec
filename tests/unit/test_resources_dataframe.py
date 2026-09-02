from unittest.mock import Mock

import pytest

from heldtospec.resources import ManagedDataFrame, cleanup_registry


class TestManagedDataFrame:
    def setup_method(self):
        cleanup_registry._scopes = [{}]
        cleanup_registry._is_cleaning = False

    def test_lifecycle(self):
        fake_df = Mock()
        fake_df.shape = (10, 10)

        mdf = ManagedDataFrame(fake_df)
        assert mdf.shape == (10, 10)  # Proxy access

        mdf.cleanup()
        with pytest.raises(RuntimeError, match="Accessing cleaned up DataFrame"):
            _ = mdf.shape

    def test_cleanup_via_registry(self):
        fake_df = Mock()
        mdf = ManagedDataFrame(fake_df)

        cleanup_registry.cleanup_all()

        assert mdf._df is None
        with pytest.raises(RuntimeError):
            _ = mdf.foo

    def test_repr(self):
        fake_df = "MyDF"
        mdf = ManagedDataFrame(fake_df)
        assert "MyDF" in repr(mdf)

        mdf.cleanup()
        assert "cleaned" in repr(mdf)
