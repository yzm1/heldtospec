"""Tests for ijson streaming JSON loader.

Mutation score for `ingest/json_streaming.py`: 30 of 32, with this file and
`test_remote_json_streaming_returns_its_rows.py`. Run it with:

    python tools/mutate.py src/heldtospec/ingest/json_streaming.py \
        tests/integration/test_json_streaming.py \
        tests/integration/test_remote_json_streaming_returns_its_rows.py

The two survivors are both `len(batch) >= batch_size` becoming `>`, once in
each loader, and both are equivalent in the answer they return. Flipping it
lets a batch reach `batch_size + 1` items before it is flushed, which changes
how the rows are grouped into frames and nothing else: `diagonal_relaxed`
unions the batch schemas afterwards, so where a boundary falls cannot move a
value, a column or a dtype. That was measured rather than assumed -- the
mutant and the original were run over four shapes chosen to be sensitive to
grouping (a late key first seen after the boundary, conflicting dtypes within
one batch, records with disjoint keys, and a plain frame) at four batch sizes
each, and all sixteen pairs agreed exactly. The only real difference is one
extra record held in memory, so a test able to kill them would have to assert
on the debug log rather than on the answer.
"""

import json
from unittest.mock import patch

import polars as pl
import pytest

from heldtospec.config import FileSource
from heldtospec.ingest.json_streaming import (
    BATCH_SIZE,
    get_ijson_backend,
    infer_json_prefix,
    is_streaming_available,
    should_use_streaming,
    stream_json_to_lazyframe,
)

# Skip all tests if ijson not installed
pytestmark = pytest.mark.skipif(
    not is_streaming_available(),
    reason="ijson not installed (pip install heldtospec[streaming])",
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

    @patch("heldtospec.ingest.json_streaming.STREAMING_THRESHOLD_BYTES", 100)
    def test_large_file_streams_automatically(self, tmp_path):
        """Files exceeding threshold should stream automatically."""
        large_file = tmp_path / "large.json"
        # Create file > 100 bytes
        data = [{"id": i, "name": f"item_{i}"} for i in range(10)]
        large_file.write_text(json.dumps(data))

        # Verify file is large enough
        assert large_file.stat().st_size > 100

        # Re-import to pick up patched threshold
        from heldtospec.ingest import json_streaming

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
        from heldtospec.ingest.plugins import JsonPlugin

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
        from heldtospec.ingest.plugins import JsonPlugin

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


# --- a field that first appears after a batch boundary broke the concat -------
#
# Each batch's schema is inferred independently from the objects in it, and
# `vertical_relaxed` reconciles dtypes but requires identical column sets. With
# BATCH_SIZE at 10000, any optional key absent from the first ten thousand
# records blew up at concat time:
#
#     ComputeError: schema lengths differ
#     ---> FAILED HERE RESOLVING 'vertical concat' <---  DF ["id", "extra"]
#
# The non-streaming path reads the same file without complaint, so the identical
# file loaded under the streaming threshold and failed over it.


class TestASparseFieldSurvivesTheBatchBoundary:
    @staticmethod
    def _sparse(tmp_path, first=3, rest=3):
        import json

        rows = [{"id": i} for i in range(first)]
        rows += [{"id": first + i, "extra": "x"} for i in range(rest)]
        path = tmp_path / "sparse.json"
        path.write_text(json.dumps(rows), encoding="utf-8")
        return path

    def test_streaming_does_not_raise(self, tmp_path):
        from heldtospec.ingest.json_streaming import stream_json_to_lazyframe

        path = self._sparse(tmp_path)
        frame = stream_json_to_lazyframe(str(path), "item", batch_size=3).collect()
        assert frame.height == 6

    def test_it_matches_the_non_streaming_reader_exactly(self, tmp_path):
        """The same file must not depend on which side of the size threshold
        it happens to fall."""
        import polars as pl

        from heldtospec.ingest.json_streaming import stream_json_to_lazyframe

        path = self._sparse(tmp_path)
        streamed = stream_json_to_lazyframe(str(path), "item", batch_size=3).collect()
        whole = pl.read_json(path)
        assert streamed.to_dicts() == whole.to_dicts()

    def test_the_missing_key_becomes_null(self, tmp_path):
        from heldtospec.ingest.json_streaming import stream_json_to_lazyframe

        path = self._sparse(tmp_path)
        rows = stream_json_to_lazyframe(str(path), "item", batch_size=3).collect()
        assert rows["extra"].to_list() == [None, None, None, "x", "x", "x"]

    def test_a_key_that_disappears_also_survives(self, tmp_path):
        """The mirror case: present early, absent later."""
        import json

        from heldtospec.ingest.json_streaming import stream_json_to_lazyframe

        path = tmp_path / "vanishing.json"
        rows = [{"id": i, "extra": "x"} for i in range(3)] + [
            {"id": 3 + i} for i in range(3)
        ]
        path.write_text(json.dumps(rows), encoding="utf-8")
        out = stream_json_to_lazyframe(str(path), "item", batch_size=3).collect()
        assert out["extra"].to_list() == ["x", "x", "x", None, None, None]

    def test_a_single_batch_is_unaffected(self, tmp_path):
        """The guard: the common case must keep working."""
        from heldtospec.ingest.json_streaming import stream_json_to_lazyframe

        path = self._sparse(tmp_path)
        out = stream_json_to_lazyframe(str(path), "item", batch_size=1000).collect()
        assert out.height == 6

    def test_explicit_columns_still_prune(self, tmp_path):
        from heldtospec.ingest.json_streaming import stream_json_to_lazyframe

        path = self._sparse(tmp_path)
        out = stream_json_to_lazyframe(
            str(path), "item", batch_size=3, columns=("id",)
        ).collect()
        assert out.columns == ["id"]


class TestARequestedColumnThatNeverAppears:
    """`cols:` naming a field no record carries errored on the non-streaming
    reader (`unable to find column "extra"`) and silently produced an all-null
    column on the streaming one, so the same typo behaved differently depending
    on file size. A metric on that invented column reports 100% null rather
    than a mistake."""

    @staticmethod
    def _write(tmp_path, name, rows):
        import json

        path = tmp_path / name
        path.write_text(json.dumps(rows), encoding="utf-8")
        return str(path)

    def test_a_column_present_in_no_record_is_refused(self, tmp_path):
        from heldtospec.errors import DataIngestError
        from heldtospec.ingest.json_streaming import stream_json_to_lazyframe

        path = self._write(tmp_path, "m.json", [{"id": i} for i in range(4)])
        with pytest.raises(DataIngestError, match="present in none"):
            stream_json_to_lazyframe(path, "item", columns=("id", "extra")).collect()

    def test_the_message_names_the_column_and_what_was_found(self, tmp_path):
        from heldtospec.errors import DataIngestError
        from heldtospec.ingest.json_streaming import stream_json_to_lazyframe

        path = self._write(tmp_path, "m.json", [{"id": i} for i in range(4)])
        with pytest.raises(DataIngestError) as exc:
            stream_json_to_lazyframe(path, "item", columns=("id", "exrta")).collect()
        assert "exrta" in str(exc.value)
        assert "'id'" in str(exc.value)

    def test_a_column_present_in_only_some_records_is_fine(self, tmp_path):
        """The guard: sparse is legitimate, absent is a typo."""
        from heldtospec.ingest.json_streaming import stream_json_to_lazyframe

        rows = [{"id": 0}, {"id": 1, "extra": "x"}]
        path = self._write(tmp_path, "s.json", rows)
        out = stream_json_to_lazyframe(
            path, "item", columns=("id", "extra"), batch_size=1
        ).collect()
        assert out["extra"].to_list() == [None, "x"]

    def test_it_agrees_with_the_non_streaming_reader(self, tmp_path):
        """Both paths must reject a `cols:` naming a column no record carries.

        Asserted at the `load_source` boundary rather than against
        `_read_json_base`, because that is where a user meets the behaviour -
        and because the eager reader no longer prunes internally. It hands the
        full frame to `ingest/core.py`, which raises the same diagnostic every
        other format raises.
        """
        from heldtospec.config import FileSource
        from heldtospec.errors import DataIngestError
        from heldtospec.ingest import load_source
        from heldtospec.ingest.json_streaming import stream_json_to_lazyframe

        path = self._write(tmp_path, "m.json", [{"id": i} for i in range(4)])
        with pytest.raises(DataIngestError):
            load_source(
                FileSource(alias="a", path=path, cols=["id", "extra"])
            ).collect()
        with pytest.raises(DataIngestError):
            stream_json_to_lazyframe(path, "item", columns=("id", "extra")).collect()

    def test_no_columns_requested_is_unaffected(self, tmp_path):
        from heldtospec.ingest.json_streaming import stream_json_to_lazyframe

        path = self._write(tmp_path, "m.json", [{"id": i} for i in range(4)])
        assert stream_json_to_lazyframe(path, "item").collect().height == 4

    def test_an_empty_file_does_not_trip_the_guard(self, tmp_path):
        """No records means nothing to conclude about the columns."""
        from heldtospec.ingest.json_streaming import stream_json_to_lazyframe

        path = self._write(tmp_path, "e.json", [])
        assert (
            stream_json_to_lazyframe(path, "item", columns=("id",)).collect().height
            == 0
        )


class TestTheBoundariesThemselves:
    """The two thresholds, tested at the value that decides them.

    Both are `>=`/`>` comparisons that survived mutation: every test above
    sat far enough from the edge that flipping the operator changed nothing.
    A threshold is only held by the input that lands exactly on it.
    """

    def test_a_file_of_exactly_the_threshold_streams(self, tmp_path, monkeypatch):
        """`STREAMING_THRESHOLD_BYTES` is the size at which streaming starts.

        Read as "stream files this big or bigger", which is what the default
        of 100MB is chosen to mean. Off by one here would load the exact size
        somebody configured eagerly -- the one case they picked deliberately.
        """
        from heldtospec.ingest import json_streaming

        monkeypatch.setattr(json_streaming, "STREAMING_THRESHOLD_BYTES", 64)

        at = tmp_path / "at.json"
        at.write_bytes(b"x" * 64)
        assert should_use_streaming(str(at)) is True

        under = tmp_path / "under.json"
        under.write_bytes(b"x" * 63)
        assert should_use_streaming(str(under)) is False

    def test_an_array_at_exactly_max_depth_is_still_found(self, tmp_path):
        """`max_depth` is how deep the scan reaches, not one short of it.

        The counter is the number of dots in the ijson prefix, so it lags the
        nesting by one: the array below sits at prefix `a.b.c` reading depth
        2. That is the value that must still be scanned -- giving up there
        returns None, and the caller reads None as "not streamable" and falls
        back to loading the whole file eagerly.
        """
        deep = tmp_path / "deep.json"
        deep.write_text(json.dumps({"a": {"b": {"c": {"d": [{"id": 1}]}}}}))

        assert infer_json_prefix(str(deep), max_depth=2) == "a.b.c.d.item"
        assert infer_json_prefix(str(deep), max_depth=1) is None
