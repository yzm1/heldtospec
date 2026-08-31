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

import functools
import http.server
import socketserver
import threading
from pathlib import Path

import pytest

from lydite.config.models import FileSource
from lydite.errors import RemoteSourceError
from lydite.ingest.plugins import GenericFilePlugin
from lydite.ingest.remote_guard import check_remote_source

HTML_PAGE = "<html><head><title>Sign in</title></head><body>login</body></html>"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    """A local HTTP server, so no test here touches the network."""
    root = tmp_path_factory.mktemp("remote")
    (root / "page.csv").write_text(HTML_PAGE)
    (root / "good.csv").write_text("id,name\n1,ada\n2,grace\n")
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
    monkeypatch.setenv("LYDITE_ALLOW_HTML_SOURCE", "1")
    check_remote_source(f"{server}/page.csv", ".csv")


def test_a_valid_csv_passes(server):
    check_remote_source(f"{server}/good.csv", ".csv")


def test_a_source_over_the_limit_is_refused(server, monkeypatch):
    monkeypatch.setenv("LYDITE_MAX_REMOTE_BYTES", "10")

    with pytest.raises(RemoteSourceError, match="over the"):
        check_remote_source(f"{server}/good.csv", ".csv")


def test_a_source_under_the_limit_passes(server, monkeypatch):
    monkeypatch.setenv("LYDITE_MAX_REMOTE_BYTES", "1000000")
    check_remote_source(f"{server}/good.csv", ".csv")


def test_no_limit_is_the_default(server, monkeypatch):
    """Unset must mean unlimited, not a default that surprises people."""
    monkeypatch.delenv("LYDITE_MAX_REMOTE_BYTES", raising=False)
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
    monkeypatch.setenv("LYDITE_MAX_REMOTE_BYTES", value)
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
