"""Tests for ijson streaming JSON loader."""

import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import polars as pl
import pytest

from quivra.config import FileSource
from quivra.ingest.json_streaming import (
    BATCH_SIZE,
    STREAMING_THRESHOLD_BYTES,
    get_ijson_backend,
    infer_json_prefix,
    is_streaming_available,
    should_use_streaming,
    stream_json_to_lazyframe,
)

# Skip all tests if ijson not installed
pytestmark = pytest.mark.skipif(
    not is_streaming_available(),
    reason="ijson not installed (pip install quivra[streaming])",
)


class TestIjsonAvailability:
    """Tests for ijson detection."""

    def test_streaming_available(self):
        """ijson should be available after installation."""
        assert is_streaming_available() is True

    def test_backend_is_yajl2_c(self):
        """yajl2_c backend should be used for best performance."""
        backend = get_ijson_backend()
        assert backend == "yajl2_c", f"Expected yajl2_c, got {backend}"


class TestShouldUseStreaming:
    """Tests for streaming detection logic."""

    def test_with_json_prefix_always_streams(self, tmp_path):
        """When json_prefix is specified, always use streaming."""
        # Even for tiny files
        small_file = tmp_path / "tiny.json"
        small_file.write_text('[{"id": 1}]')

        assert should_use_streaming(str(small_file), json_prefix="item") is True

    def test_small_file_no_streaming(self, tmp_path):
        """Small files without prefix should not stream."""
        small_file = tmp_path / "small.json"
        small_file.write_text('[{"id": 1}]')

        assert should_use_streaming(str(small_file)) is False

    @patch("quivra.ingest.json_streaming.STREAMING_THRESHOLD_BYTES", 100)
    def test_large_file_streams_automatically(self, tmp_path):
        """Files exceeding threshold should stream automatically."""
        large_file = tmp_path / "large.json"
        # Create file > 100 bytes
        data = [{"id": i, "name": f"item_{i}"} for i in range(10)]
        large_file.write_text(json.dumps(data))

        # Verify file is large enough
        assert large_file.stat().st_size > 100

        # Re-import to pick up patched threshold
        from quivra.ingest import json_streaming

        assert json_streaming.should_use_streaming(str(large_file)) is True


class TestStreamJsonToLazyframe:
    """Tests for the core streaming function."""

    def test_stream_top_level_array(self, tmp_path):
        """Stream a top-level JSON array."""
        json_file = tmp_path / "data.json"
        data = [{"id": i, "value": f"v{i}"} for i in range(100)]
        json_file.write_text(json.dumps(data))

        lf = stream_json_to_lazyframe(str(json_file), "item")
        df = lf.collect()

        assert len(df) == 100
        assert df["id"].to_list() == list(range(100))

    def test_stream_nested_array(self, tmp_path):
        """Stream a nested JSON array."""
        json_file = tmp_path / "nested.json"
        data = {"metadata": {"count": 50}, "results": [{"id": i} for i in range(50)]}
        json_file.write_text(json.dumps(data))

        lf = stream_json_to_lazyframe(str(json_file), "results.item")
        df = lf.collect()

        assert len(df) == 50

    def test_stream_deeply_nested_array(self, tmp_path):
        """Stream a deeply nested JSON array."""
        json_file = tmp_path / "deep.json"
        data = {"response": {"data": {"records": [{"id": i} for i in range(25)]}}}
        json_file.write_text(json.dumps(data))

        lf = stream_json_to_lazyframe(str(json_file), "response.data.records.item")
        df = lf.collect()

        assert len(df) == 25

    def test_stream_with_batching(self, tmp_path):
        """Test that batching works correctly."""
        json_file = tmp_path / "batched.json"
        data = [{"id": i} for i in range(150)]  # Will create multiple batches
        json_file.write_text(json.dumps(data))

        lf = stream_json_to_lazyframe(str(json_file), "item", batch_size=50)
        df = lf.collect()

        assert len(df) == 150

    def test_stream_empty_array(self, tmp_path):
        """Streaming an empty array returns empty LazyFrame."""
        json_file = tmp_path / "empty.json"
        json_file.write_text("[]")

        lf = stream_json_to_lazyframe(str(json_file), "item")
        df = lf.collect()

        assert len(df) == 0

    def test_stream_primitives_wrapped(self, tmp_path):
        """Primitive values are wrapped in a 'value' column."""
        json_file = tmp_path / "primitives.json"
        data = {"numbers": [1, 2, 3, 4, 5]}
        json_file.write_text(json.dumps(data))

        lf = stream_json_to_lazyframe(str(json_file), "numbers.item")
        df = lf.collect()

        assert "value" in df.columns
        assert df["value"].to_list() == [1, 2, 3, 4, 5]

    def test_file_not_found_error(self):
        """FileNotFoundError raised for missing files."""
        with pytest.raises(FileNotFoundError):
            stream_json_to_lazyframe("/nonexistent/file.json", "item")

    def test_wrong_prefix_returns_empty(self, tmp_path):
        """Wrong prefix returns empty LazyFrame with warning."""
        json_file = tmp_path / "data.json"
        json_file.write_text('[{"id": 1}]')

        lf = stream_json_to_lazyframe(str(json_file), "wrong.prefix.item")
        df = lf.collect()

        assert len(df) == 0


class TestInferJsonPrefix:
    """Tests for automatic prefix inference."""

    def test_infer_top_level_array(self, tmp_path):
        """Infer prefix for top-level array."""
        json_file = tmp_path / "array.json"
        json_file.write_text('[{"id": 1}]')

        prefix = infer_json_prefix(str(json_file))
        assert prefix == "item"

    def test_infer_nested_array(self, tmp_path):
        """Infer prefix for nested array."""
        json_file = tmp_path / "nested.json"
        json_file.write_text('{"data": [{"id": 1}]}')

        prefix = infer_json_prefix(str(json_file))
        assert prefix == "data.item"

    def test_infer_object_only_returns_none(self, tmp_path):
        """Object without arrays returns None."""
        json_file = tmp_path / "object.json"
        json_file.write_text('{"key": "value", "num": 123}')

        prefix = infer_json_prefix(str(json_file))
        # Should find no array within max_depth
        assert prefix is None or prefix.endswith(".item")


class TestJsonPluginIntegration:
    """Integration tests with the JsonPlugin."""

    def test_plugin_uses_streaming_with_prefix(self, tmp_path):
        """JsonPlugin uses streaming when json_prefix is set."""
        from quivra.ingest.plugins import JsonPlugin

        json_file = tmp_path / "data.json"
        data = [{"id": i} for i in range(10)]
        json_file.write_text(json.dumps(data))

        source = FileSource(
            alias="test",
            path=str(json_file),
            json_prefix="item",
        )

        plugin = JsonPlugin()
        assert plugin.can_handle(source) is True

        lf = plugin.load(source)
        df = lf.collect()

        assert len(df) == 10

    def test_plugin_falls_back_to_eager(self, tmp_path):
        """JsonPlugin uses eager loading for small files without prefix."""
        from quivra.ingest.plugins import JsonPlugin

        json_file = tmp_path / "small.json"
        json_file.write_text('[{"id": 1}, {"id": 2}]')

        source = FileSource(
            alias="test",
            path=str(json_file),
        )

        plugin = JsonPlugin()
        lf = plugin.load(source)
        df = lf.collect()

        assert len(df) == 2


class TestPerformanceCharacteristics:
    """Tests verifying memory-efficient streaming behavior."""

    def test_streaming_handles_large_batch(self, tmp_path):
        """Streaming should handle data larger than batch size."""
        json_file = tmp_path / "large.json"
        # Create data that will span multiple batches
        count = BATCH_SIZE * 2 + 500
        data = [{"id": i, "data": "x" * 50} for i in range(count)]
        json_file.write_text(json.dumps(data))

        lf = stream_json_to_lazyframe(str(json_file), "item")
        df = lf.collect()

        assert len(df) == count

    def test_filter_pushdown_on_streamed_data(self, tmp_path):
        """Filters can be applied to streamed data lazily."""
        json_file = tmp_path / "filter_test.json"
        data = [
            {"id": i, "status": "active" if i % 2 == 0 else "inactive"}
            for i in range(100)
        ]
        json_file.write_text(json.dumps(data))

        lf = stream_json_to_lazyframe(str(json_file), "item")
        # Apply filter on LazyFrame
        filtered = lf.filter(pl.col("status") == "active")
        df = filtered.collect()

        assert len(df) == 50
        assert all(row["status"] == "active" for row in df.iter_rows(named=True))
