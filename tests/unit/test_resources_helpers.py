import os
from unittest.mock import MagicMock, Mock

import pytest

from quivra.resources import (
    ManagedDBConnection,
    ManagedFileHandle,
    ManagedTempFile,
    cleanup_registry,
)


class TestManagedFileHandle:
    def setup_method(self):
        cleanup_registry._scopes = [{}]
        cleanup_registry._is_cleaning = False

    def test_file_handle_lifecycle(self):
        # Create a real file first
        with ManagedTempFile(mode="w", delete=False) as tmp:
            tmp.write("data")
            tmp_path = tmp.path

        try:
            # Test ManagedFileHandle
            with ManagedFileHandle(tmp_path, "r") as handle:
                assert handle.read() == "data"
                assert not handle._file.closed

            # Should be closed now
            assert handle._file.closed
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_file_handle_methods(self):
        with ManagedTempFile(mode="w", delete=False) as tmp:
            tmp.write("12345")
            tmp_path = tmp.path

        try:
            handle = ManagedFileHandle(tmp_path, "r")
            assert handle.read(2) == "12"
            assert handle.tell() == 2
            handle.seek(0)
            assert handle.read(1) == "1"
            handle.cleanup()
            assert handle._file.closed
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)


class TestManagedDBConnection:
    def setup_method(self):
        cleanup_registry._scopes = [{}]
        cleanup_registry._is_cleaning = False

    def test_sqlalchemy_style_dispose(self):
        mock_engine = MagicMock()
        # Setup mock to have dispose but not close (simulating engine)
        del mock_engine.close

        with ManagedDBConnection(mock_engine, name="sql-engine") as conn:
            assert "sql-engine" in cleanup_registry._current_scope

        mock_engine.dispose.assert_called_once()
        assert "sql-engine" not in cleanup_registry._current_scope

    def test_dbapi_style_close(self):
        mock_conn = MagicMock()
        # Setup mock to have close but not dispose
        del mock_conn.dispose

        with ManagedDBConnection(mock_conn, name="db-conn") as conn:
            pass

        mock_conn.close.assert_called_once()

    def test_cleanup_failure_resilience(self):
        mock_conn = MagicMock()
        mock_conn.close.side_effect = RuntimeError("DB Error")

        conn = ManagedDBConnection(mock_conn, name="bad-conn")

        # Should catch exception and log it, not raise
        conn.cleanup()
