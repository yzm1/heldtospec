"""A remote fetch that returns a login page must not be parsed as data.

The defect this guards, reproduced before it was written: an HTTP source
serving `text/html` at a `.csv` URL -- an expired session, a captive portal,
an error page answering 200 -- is read by Polars without complaint. The
result is a frame of *zero rows* whose single column name is the HTML:

    (0, 1) ['<html><head><title>Sign in</title></head><body>...']

Downstream that is either a green run over no data, or a `row_count`
violation blaming the data for a fetch that never succeeded. Nothing anywhere
in the output says the file was not retrieved.

The size ceiling shares the same metadata call. It is a guard against a
mistyped path, not a security boundary: the server chooses the
`Content-Length` it reports, may omit it under chunked encoding, and can
serve different bytes to the next request. The tests below assert it behaves
as the former and make no claim about the latter.
"""

import contextlib
import functools
import http.server
import os
import socketserver
import threading
from pathlib import Path

import pytest

from heldtospec.config.models import FileSource
from heldtospec.errors import RemoteSourceError
from heldtospec.ingest.plugins import GenericFilePlugin
from heldtospec.ingest.remote_guard import check_remote_source

HTML_PAGE = "<html><head><title>Sign in</title></head><body>login</body></html>"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    """A local HTTP server, so no test here touches the network."""
    root = tmp_path_factory.mktemp("remote")
    (root / "page.csv").write_text(HTML_PAGE)
    (root / "good.csv").write_text("id,name\n1,ada\n2,grace\n")
    # Exactly one KiB, so the ceiling can be probed from both sides of its
    # own boundary and the refusal's units can be read back.
    (root / "kib.csv").write_bytes(b"x" * 1023 + b"\n")  # no CRLF on Windows
    (root / "report.html").write_text(HTML_PAGE)

    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):  # keep the test output readable
            pass

        def guess_type(self, path):
            return "text/html" if path.endswith((".html", "page.csv")) else "text/csv"

    httpd = socketserver.TCPServer(
        ("127.0.0.1", 0), functools.partial(Handler, directory=str(root))
    )
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    # Without this the listening socket is collected unclosed, which pytest
    # surfaces as an unraisable-exception error at teardown.
    httpd.server_close()


def test_html_served_where_a_csv_was_expected_is_refused(server):
    with pytest.raises(RemoteSourceError) as excinfo:
        check_remote_source(f"{server}/page.csv", ".csv")

    message = str(excinfo.value)
    assert "text/html" in message
    # The message has to name the likely cause, or the reader is left with
    # "unexpected content type" and no idea that their token expired.
    assert "authentication" in message


def test_the_refusal_reaches_a_real_load(server):
    """Not just the helper: the plugin must call it before parsing."""
    plugin = GenericFilePlugin()
    source = FileSource(alias="a", path=f"{server}/page.csv")

    with pytest.raises(RemoteSourceError):
        plugin.load(source)


def test_an_html_source_is_allowed_when_that_is_what_was_asked_for(server):
    """`.html` is excluded: an HTML file served as HTML is not a mistake."""
    check_remote_source(f"{server}/report.html", ".html")


def test_the_escape_hatch_permits_html(server, monkeypatch):
    """A guard with no way past it gets deleted rather than configured."""
    monkeypatch.setenv("HELDTOSPEC_ALLOW_HTML_SOURCE", "1")
    check_remote_source(f"{server}/page.csv", ".csv")


def test_a_valid_csv_passes(server):
    check_remote_source(f"{server}/good.csv", ".csv")


def test_a_source_over_the_limit_is_refused(server, monkeypatch):
    monkeypatch.setenv("HELDTOSPEC_MAX_REMOTE_BYTES", "10")

    with pytest.raises(RemoteSourceError, match="over the"):
        check_remote_source(f"{server}/good.csv", ".csv")


def test_a_source_under_the_limit_passes(server, monkeypatch):
    monkeypatch.setenv("HELDTOSPEC_MAX_REMOTE_BYTES", "1000000")
    check_remote_source(f"{server}/good.csv", ".csv")


def test_no_limit_is_the_default(server, monkeypatch):
    """Unset must mean unlimited, not a default that surprises people."""
    monkeypatch.delenv("HELDTOSPEC_MAX_REMOTE_BYTES", raising=False)
    check_remote_source(f"{server}/good.csv", ".csv")


@pytest.mark.parametrize("value", ["", "   ", "not-a-number", "0", "-5"])
def test_an_unusable_limit_disables_the_check_rather_than_failing(
    server, monkeypatch, value, caplog
):
    """The opposite of `file_mode`, and deliberately so.

    `file_mode` refuses a bad value because writing the file anyway leaves it
    exposed under a config that says otherwise. Here a bad value means no
    ceiling, which is the behaviour with the variable unset -- refusing to run
    at all would turn a typo in an environment variable into a broken
    pipeline, and there is nothing unsafe to fall back to.
    """
    monkeypatch.setenv("HELDTOSPEC_MAX_REMOTE_BYTES", value)
    check_remote_source(f"{server}/good.csv", ".csv")


def test_metadata_that_cannot_be_read_does_not_block_the_load():
    """The real read produces the actionable error; the guard must not pre-empt it.

    An unreachable host, an unsupported protocol or a permission quirk in
    `info()` has to fall through to the loader, whose error names the actual
    problem. A guard that fails closed on its own metadata call breaks working
    setups and gets removed.
    """
    check_remote_source("https://127.0.0.1:1/nope.csv", ".csv")


def test_a_local_path_is_never_pre_flighted(tmp_path: Path):
    """Only remote paths reach the guard; local reads keep their own errors."""
    plugin = GenericFilePlugin()
    target = tmp_path / "local.csv"
    target.write_text("id\n1\n")

    frame = plugin.load(FileSource(alias="a", path=str(target)))

    assert frame.collect().shape == (1, 1)


# The pre-flight added with this guard could itself hang. A server that
# accepts the connection and then says nothing blocked `fs.info()` forever,
# so the check meant to catch a bad remote source became a way to stall on
# one. `--timeout` cannot help: it is a cooperative checkpoint, reached only
# once the call returns.


def _stalled_server():
    """A socket that accepts and never answers. Nothing here touches a network."""
    import socket
    import threading
    import time

    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)

    def accept_and_say_nothing():
        try:
            connection, _ = listener.accept()
            time.sleep(120)
            connection.close()
        except OSError:
            pass

    threading.Thread(target=accept_and_say_nothing, daemon=True).start()
    return listener, listener.getsockname()[1]


def test_a_server_that_never_answers_does_not_stall_the_pre_flight(monkeypatch):
    import threading
    import time

    listener, port = _stalled_server()
    monkeypatch.setenv("HELDTOSPEC_REMOTE_TIMEOUT", "2")
    finished: list[float] = []
    started = time.monotonic()

    def call():
        # Any outcome is fine; the assertion is about *when*, not what.
        with contextlib.suppress(Exception):
            check_remote_source(f"http://127.0.0.1:{port}/data.csv", ".csv")
        finished.append(time.monotonic() - started)

    worker = threading.Thread(target=call, daemon=True)
    worker.start()
    worker.join(timeout=30)
    listener.close()

    assert finished, "the pre-flight never returned; it used to block indefinitely"
    # fsspec's HTTP `info` tries HEAD and falls back to GET, so the wall clock
    # is up to twice the configured deadline. The assertion allows for that
    # rather than pretending one attempt is made.
    assert finished[0] < 15, f"returned after {finished[0]:.1f}s, far past the deadline"


@pytest.mark.parametrize("value", ["", "   ", "not-a-number", "0", "-1"])
def test_an_unusable_deadline_falls_back_to_the_default(value, monkeypatch):
    """Zero and negative mean "no deadline", which is the state this ends.

    Unlike the size ceiling, an unset or broken value here must not disable
    the check -- doing that restores the hang, silently, on the setting whose
    whole purpose is preventing it.
    """
    from heldtospec.ingest.remote_guard import (
        _DEFAULT_TIMEOUT_SECONDS,
        _configured_timeout,
    )

    monkeypatch.setenv("HELDTOSPEC_REMOTE_TIMEOUT", value)

    assert _configured_timeout() == _DEFAULT_TIMEOUT_SECONDS


def test_a_deadline_is_only_applied_to_http():
    """`s3fs` and `gcsfs` bring their own timeouts and retry policies.

    Overriding those from here would replace a tuned default with a guess.
    """
    from heldtospec.ingest.remote_guard import _filesystem_options

    assert _filesystem_options("https://host/f.csv", 5.0)
    assert _filesystem_options("http://host/f.csv", 5.0)
    assert _filesystem_options("s3://bucket/key.csv", 5.0) == {}
    assert _filesystem_options("gs://bucket/key.csv", 5.0) == {}


def test_a_stalled_server_fails_rather_than_falling_through_to_the_read():
    """The pre-flight fails open, except on a stall -- and that exception matters.

    Everything else here falls through so the real read can produce the
    actionable error. A stall cannot, because the read has no deadline to fall
    through to: Polars reads via `object_store`, which ignores unknown
    `storage_options` keys entirely. `timeout`, `connect_timeout` and an
    invented key all produce the same error, so there is no way to bound the
    read. Handing a known-unresponsive server to it would hang the process.
    """
    import threading
    import time

    listener, port = _stalled_server()
    os.environ["HELDTOSPEC_REMOTE_TIMEOUT"] = "2"
    outcome: list[BaseException | None] = []

    def call():
        try:
            check_remote_source(f"http://127.0.0.1:{port}/data.csv", ".csv")
        except Exception as exc:
            outcome.append(exc)
        else:
            outcome.append(None)

    started = time.monotonic()
    worker = threading.Thread(target=call, daemon=True)
    worker.start()
    worker.join(timeout=40)
    listener.close()
    os.environ.pop("HELDTOSPEC_REMOTE_TIMEOUT", None)

    assert outcome, "the guard never returned"
    assert isinstance(outcome[0], RemoteSourceError), (
        f"a stalled server produced {outcome[0]!r}; it must raise so the read "
        "is never attempted"
    )
    assert "did not respond" in str(outcome[0])
    assert time.monotonic() - started < 25


def test_a_refused_connection_still_falls_through():
    """Fast failures are benign: the real read gives the better message.

    This is the case the stall check must not swallow -- it fails in
    milliseconds, nowhere near the deadline.
    """
    assert check_remote_source("http://127.0.0.1:1/nope.csv", ".csv") is None


def test_an_unsupported_protocol_still_falls_through():
    assert check_remote_source("weird://host/f.csv", ".csv") is None


def test_a_slow_failure_on_a_protocol_with_no_deadline_is_not_a_stall(monkeypatch):
    """Regression: "took longer than the deadline" is not "timed out".

    The stall check was applied to every protocol, but the deadline is only
    *imposed* on HTTP. On anything else, exceeding it means the call was slow.
    Azure's credential chain takes over 30 seconds to exhaust itself before
    reporting an ordinary auth failure, so three integration tests started
    seeing `_RemoteStalled` where they expected a 403 -- a clear error
    replaced by a wrong diagnosis.

    Every unit test here passed while that was broken; only the full suite
    caught it.
    """
    monkeypatch.setenv("HELDTOSPEC_REMOTE_TIMEOUT", "0.001")

    # Any non-HTTP protocol: no deadline is set, so however long this takes,
    # it must fall through to let the real read report the real problem.
    assert check_remote_source("s3://bucket/key.csv", ".csv") is None
    assert check_remote_source("gs://bucket/key.csv", ".csv") is None


def test_the_deadline_is_recorded_as_applied_only_for_http():
    """The gate above is only correct if this stays true."""
    from heldtospec.ingest.remote_guard import _filesystem_options

    assert _filesystem_options("http://host/f.csv", 1.0) != {}
    assert _filesystem_options("https://host/f.csv", 1.0) != {}
    for other in ("s3://b/k", "gs://b/k", "abfs://c@a.dfs.core.windows.net/k"):
        assert _filesystem_options(other, 1.0) == {}


# The pre-flight must not cost more than it can possibly be worth.
#
# Measured with no credentials present, on this call alone:
#
#     abfs://   85.10s
#     gs://     24.24s
#     s3://      0.14s
#
# Azure and GCS walk their whole credential chain before failing, so the
# guard added exactly the kind of delay it was written to prevent, and paid
# it *before* the real read did the same work again. Three tests in
# `test_remote_sources.py` went from 5s to 256s between them, which is how it
# was noticed -- as a slow suite, not as a slow product, though it was both.
#
# The fix is not a shorter timeout. It is that on those protocols the call
# cannot return an answer anything reads: object storage does not serve login
# pages, and the stall deadline is imposed on HTTP alone. With no byte ceiling
# configured there is no third question either, so the call is skipped.


def test_cloud_protocols_are_not_consulted_without_a_ceiling(monkeypatch):
    """No metadata call at all, so no credential chain to walk."""
    monkeypatch.delenv("HELDTOSPEC_MAX_REMOTE_BYTES", raising=False)
    calls = []

    import fsspec

    def record(*args, **kwargs):
        calls.append(args[0] if args else None)
        raise AssertionError("the pre-flight consulted the filesystem")

    monkeypatch.setattr(fsspec.core, "url_to_fs", record)

    for path in (
        "s3://bucket/key.csv",
        "gs://bucket/key.csv",
        "abfs://container@account.dfs.core.windows.net/key.csv",
    ):
        assert check_remote_source(path, ".csv") is None

    assert not calls, f"the filesystem was consulted for {calls}"


def test_a_configured_ceiling_brings_the_check_back(monkeypatch):
    """The size cap is the one question that applies to every protocol.

    Skipping unconditionally would silently disable `HELDTOSPEC_MAX_REMOTE_BYTES`
    everywhere except HTTP, which is a quieter defect than the slowness it
    was meant to fix.
    """
    monkeypatch.setenv("HELDTOSPEC_MAX_REMOTE_BYTES", "1000000")
    consulted = []

    import fsspec

    real = fsspec.core.url_to_fs

    def record(*args, **kwargs):
        consulted.append(args[0] if args else None)
        return real(*args, **kwargs)

    monkeypatch.setattr(fsspec.core, "url_to_fs", record)

    check_remote_source("s3://bucket/key.csv", ".csv")

    assert consulted, "a configured ceiling must still be enforced on s3"


def test_http_is_always_consulted(monkeypatch, server):
    """HTML-instead-of-data is HTTP's problem and does not need a ceiling."""
    monkeypatch.delenv("HELDTOSPEC_MAX_REMOTE_BYTES", raising=False)

    with pytest.raises(RemoteSourceError):
        check_remote_source(f"{server}/page.csv", ".csv")


def test_a_source_of_exactly_the_limit_is_allowed(server, monkeypatch):
    """The ceiling is a maximum, not a strict upper bound.

    `HELDTOSPEC_MAX_REMOTE_BYTES=1048576` reads as "up to a mebibyte", and a
    file of exactly that size is within it. The off-by-one in the other
    direction is invisible: it refuses only the single size a person is most
    likely to have chosen deliberately, and the message blames the file.
    """
    monkeypatch.setenv("HELDTOSPEC_MAX_REMOTE_BYTES", "1024")
    check_remote_source(f"{server}/kib.csv", ".csv")

    monkeypatch.setenv("HELDTOSPEC_MAX_REMOTE_BYTES", "1023")
    with pytest.raises(RemoteSourceError, match="over the"):
        check_remote_source(f"{server}/kib.csv", ".csv")


def test_the_refusal_states_both_sizes_in_units_a_person_can_read(server, monkeypatch):
    """The message is the whole output of this guard, so its numbers must land.

    A refusal that says "1024.0 B, over the 512.0 B limit" is arithmetic the
    reader has to do; one that says "1.0 KiB" is an answer. Both halves are
    formatted by the same function, and it is exercised at both ends here:
    the file is at the exact step where the unit rolls over, and the limit is
    one byte below it, where it must not.
    """
    monkeypatch.setenv("HELDTOSPEC_MAX_REMOTE_BYTES", "512")

    with pytest.raises(RemoteSourceError) as excinfo:
        check_remote_source(f"{server}/kib.csv", ".csv")

    message = str(excinfo.value)
    assert "is 1.0 KiB," in message, message
    assert "the 512 B limit" in message, message


def test_a_reply_arriving_exactly_on_the_deadline_is_a_stall(monkeypatch):
    """The deadline is the last instant that is late, not the first that is fine.

    `HELDTOSPEC_REMOTE_TIMEOUT` is what fsspec was given, so a failure at
    exactly that mark is the deadline firing -- the one reading of it that
    cannot be a coincidence. Treating it as an ordinary error falls through
    to a read that has no deadline of its own and hangs.

    The clock is supplied rather than waited on: no real elapsed time lands
    on the boundary, so a test that slept could never reach this branch.
    """
    import fsspec

    from heldtospec.ingest import remote_guard

    monkeypatch.setenv("HELDTOSPEC_REMOTE_TIMEOUT", "5")

    def refuse(*args, **kwargs):
        raise OSError("connection reset")

    ticks = iter([100.0, 105.0])
    monkeypatch.setattr(fsspec.core, "url_to_fs", refuse)
    monkeypatch.setattr(remote_guard.time, "monotonic", lambda: next(ticks))

    with pytest.raises(RemoteSourceError, match="did not respond within 5s"):
        check_remote_source("http://127.0.0.1:1/data.csv", ".csv")
