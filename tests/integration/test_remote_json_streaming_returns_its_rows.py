"""A remote streamed JSON source must deliver the rows it read.

The defect this was written against, found by mutation testing and confirmed
against a real HTTP server: `stream_json_remote` iterated the parsed items and
never accumulated them. Every remote streaming read returned an empty frame:

    local : (5, 2) ['id', 'name']
    remote: (0, 0) []

Nothing failed. The function logged "No items found at prefix 'data.item'" at
WARNING and returned `pl.LazyFrame()`, so a run over a remote source produced a
green verdict over zero rows -- the same shape the remote guard exists to
prevent, arriving through a different door. `item_count` stayed at zero too,
which disabled the guard below it: a `cols:` naming a column no record carries
is supposed to raise rather than invent a column of nulls, and on this path it
could not.

The local reader is the oracle throughout. The two functions exist to give the
same answer over the same bytes, and the only thing that should differ is where
the bytes came from -- so every case here asserts against it rather than
against a literal, and a rewrite that changes both consistently stays green for
the right reason.
"""

from __future__ import annotations

import functools
import http.server
import json
import socketserver
import threading
from typing import Any

import polars as pl
import pytest

from heldtospec.errors import DataIngestError
from heldtospec.ingest.json_streaming import (
    is_streaming_available,
    stream_json_remote,
    stream_json_to_lazyframe,
)

pytestmark = pytest.mark.skipif(
    not is_streaming_available(), reason="ijson is not installed"
)


@pytest.fixture(scope="module")
def serve(tmp_path_factory):
    """A local HTTP server, so no test here touches the network."""
    root = tmp_path_factory.mktemp("remote_json")

    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):  # keep the test output readable
            pass

    httpd = socketserver.TCPServer(
        ("127.0.0.1", 0), functools.partial(Handler, directory=str(root))
    )
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    written: dict[str, str] = {}

    def publish(name: str, payload: Any) -> tuple[str, str]:
        """Write a document once and return (local path, url) for the same bytes."""
        path = root / name
        if name not in written:
            path.write_text(json.dumps(payload))
            written[name] = str(path)
        return written[name], f"{base}/{name}"

    yield publish
    httpd.shutdown()
    httpd.server_close()


def both(publish, name: str, payload: Any, **kwargs: Any) -> tuple[pl.DataFrame, ...]:
    """Read the same bytes from disk and over HTTP."""
    path, url = publish(name, payload)
    return (
        stream_json_to_lazyframe(path, **kwargs).collect(),
        stream_json_remote(url, **kwargs).collect(),
    )


def test_the_rows_arrive(serve):
    """The regression itself: the remote read returned nothing at all."""
    payload = {"data": [{"id": i, "name": f"n{i}"} for i in range(5)]}
    local, remote = both(serve, "rows.json", payload, json_prefix="data.item")

    assert remote.height == 5, (
        f"a remote streamed read returned {remote.height} of 5 rows; a run over "
        "this source would pass over no data"
    )
    assert remote.to_dicts() == local.to_dicts()
    assert remote.columns == local.columns


def test_it_streams_past_a_batch_boundary(serve):
    """More items than one batch must not lose the batches already flushed."""
    payload = {"data": [{"id": i} for i in range(7)]}
    local, remote = both(
        serve, "batched.json", payload, json_prefix="data.item", batch_size=2
    )

    assert [r["id"] for r in remote.to_dicts()] == list(range(7))
    assert remote.to_dicts() == local.to_dicts()


def test_a_key_appearing_after_the_first_batch_is_kept(serve):
    """The batches are unioned, not required to share a schema.

    Each batch infers its own schema, so an optional key first seen after the
    boundary is absent from the frames before it. A plain vertical concat
    raises `schema lengths differ` on exactly this input; the local reader
    fills it with null, and the remote one must not disagree.
    """
    payload = {"data": [{"id": 0}, {"id": 1}, {"id": 2, "extra": "late"}]}
    local, remote = both(
        serve, "late_key.json", payload, json_prefix="data.item", batch_size=2
    )

    assert set(remote.columns) == {"id", "extra"}
    assert remote.to_dicts() == local.to_dicts()
    assert remote.sort("id")["extra"].to_list() == [None, None, "late"]


def test_a_bare_value_becomes_a_column_rather_than_an_error(serve):
    """Items that are not objects still have to land somewhere."""
    payload = {"data": [1, 2, 3]}
    local, remote = both(serve, "scalars.json", payload, json_prefix="data.item")

    assert remote.columns == ["value"]
    assert remote.to_dicts() == local.to_dicts()


def test_a_column_no_record_carries_is_refused(serve):
    """A `cols:` typo must error, not quietly produce a column of nulls.

    Pruning with `obj.get(k)` invents the key, so the same typo that raises on
    a small file would report 100% null on a large one. This is the guard the
    missing `item_count` had switched off.
    """
    payload = {"data": [{"id": 0}, {"id": 1}]}
    _, url = serve("typo.json", payload)

    with pytest.raises(DataIngestError) as excinfo:
        stream_json_remote(url, "data.item", columns=("id", "naem")).collect()

    message = str(excinfo.value)
    assert "naem" in message, message
    assert "none of its 2 records" in message, message
    assert "['id']" in message, message


def test_a_column_only_some_records_carry_is_fine(serve):
    """Absent from one record is not absent from all; only the latter is a typo."""
    payload = {"data": [{"id": 0, "opt": "a"}, {"id": 1}]}
    local, remote = both(
        serve, "partial.json", payload, json_prefix="data.item", columns=("id", "opt")
    )

    assert remote.to_dicts() == local.to_dicts()
    assert remote.sort("id")["opt"].to_list() == ["a", None]


def test_a_prefix_matching_nothing_is_empty_rather_than_wrong(serve):
    """No items is a real answer, and it must be the empty frame."""
    payload = {"data": [{"id": 0}]}
    local, remote = both(serve, "nomatch.json", payload, json_prefix="absent.item")

    assert remote.height == 0
    assert remote.columns == local.columns
