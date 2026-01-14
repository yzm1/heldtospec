import os

import fsspec
import pytest

from quivra.resources import ManagedFsspecFile, cleanup_registry


class TestManagedFsspecFile:
    def setup_method(self):
        # Reset registry
        # Accessing private members for testing, assuming typical registry structure
        if hasattr(cleanup_registry, "_scopes"):
            cleanup_registry._scopes = [{}]
        if hasattr(cleanup_registry, "_is_cleaning"):
            cleanup_registry._is_cleaning = False

    def test_managed_fsspec_file_read(self, tmp_path):
        # Create a dummy file
        p = tmp_path / "test.txt"
        p.write_text("hello fsspec", encoding="utf-8")

        # Test reading
        with ManagedFsspecFile(str(p), mode="r", encoding="utf-8") as f:
            content = f.read()
            assert content == "hello fsspec"

    def test_cleanup_on_registry_action(self, tmp_path):
        p = tmp_path / "test_cleanup.txt"
        p.write_text("cleanup me", encoding="utf-8")

        # Use without context manager
        managed_file = ManagedFsspecFile(str(p), mode="r", encoding="utf-8")
        assert managed_file.read() == "cleanup me"

        # Clean up
        cleanup_registry.cleanup_all()

        # File handle should be closed.
        # Accessing read should fail on closed file.
        with pytest.raises(ValueError, match="I/O operation on closed file"):
            managed_file.read()
