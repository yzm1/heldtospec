# tests/metrics/test_metrics_source_validation.py
import os
import sys
from unittest.mock import MagicMock, patch

import polars as pl
import pytest
import requests

# Add src to path to allow imports
sys.path.append(
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../src"))
)

from heldtospec.metrics.network.source_validation import (
    ResearchSourceHallucinationProxy,
    ResearchSourceUrlValidity,
)


@pytest.fixture
def url_list_lf():
    # Input data where 'sources' is a list column
    return pl.LazyFrame(
        {
            "sources": [
                ["http://example.com/ok", "https://example.com/redirect"],
                ["http://example.com/notfound", "invalid-url", None],
                ["http://example.com/timeout", "http://example.com/error"],
            ]
        }
    )


@pytest.fixture
def url_string_lf():
    # Input data where 'sources' is already exploded (string column)
    return pl.LazyFrame(
        {
            "sources": [
                "http://example.com/ok",
                "https://example.com/redirect",
                "http://example.com/notfound",
                "invalid-url",
                None,
                "http://example.com/timeout",
                "http://example.com/error",
            ]
        }
    )


@patch("requests.head")
def test_research_source_url_validity(
    mock_head, url_string_lf
):  # Use url_string_lf fixture
    metric = ResearchSourceUrlValidity()

    def side_effect(*args, **_kwargs):
        url = args[0]
        mock_resp = MagicMock()
        if url == "http://example.com/ok":
            mock_resp.status_code = 200
        elif url == "https://example.com/redirect":
            # Simulate final status after redirect for HEAD
            mock_resp.status_code = 200  # Often HEAD on redirect URL gives 200
        elif url == "http://example.com/notfound":
            mock_resp.status_code = 404
        elif url == "http://example.com/error":
            mock_resp.status_code = 500
        elif url == "http://example.com/timeout":
            raise requests.exceptions.Timeout("Simulated timeout")
        else:
            # invalid-url will not be checked by _check_url_status
            # Let's assume any other unexpected URL gets a generic error during HEAD
            mock_resp.status_code = 503  # Example for unexpected URLs

        return mock_resp

    mock_head.side_effect = side_effect

    # `allow_network` is required now - the metric opens connections to
    # addresses taken from the data. `allow_private_hosts` skips the DNS
    # resolution check, which would otherwise make this test depend on the
    # machine being able to resolve example.com.
    result = metric(url_string_lf, allow_network=True, allow_private_hosts=True)

    assert result.value is not None
    # Six non-null values reach the checker. Five are http(s) URLs and get a
    # request; 'invalid-url' is not a URL at all, is never contacted, and is
    # now counted as SKIPPED rather than as a broken link.
    #
    # `checked_count` used to be `len(series)` - the number of values, not the
    # number checked - so `invalid_count = checked_count - valid_count` counted
    # every malformed string as a broken link. This test's own comment called
    # 'invalid-url' an "Exception", which it never was.
    assert result.details["checked_count"] == 5
    assert result.details["skipped_count"] == 1
    assert result.details["total_count"] == 6

    # Valid: ok, redirect -> 2
    assert result.details["valid_count"] == 2

    # Invalid: notfound (404), timeout (408), error (500) -> 3
    assert result.details["invalid_count"] == 3

    # Score: 2 / 5 * 100 = 40.0, over the URLs actually checked
    assert result.value == pytest.approx(40.0, abs=0.1)


def test_research_source_hallucination_proxy_placeholder():
    metric = ResearchSourceHallucinationProxy()
    df = pl.LazyFrame(
        {
            "citations": [
                "Valid Journal Name, Vol 1",
                "Conf. on Stuff 2024",
                "Made up source",
                None,
            ]
        }
    )
    result = metric(df.select("citations"))

    # This used to be `if result.error: pytest.skip("Skipping LLM test: ...")`,
    # which made the test unable to fail for the one reason that matters: a
    # broken metric returns an error, and the test would report "skipped".
    #
    # The guard also deferred to something that is not there. This metric runs
    # a length-and-substring heuristic and says so itself - it logs "is a
    # placeholder heuristic, not an LLM check" - so there is no LLM, no API
    # key, and no legitimate reason for it to error on a plain string column.
    # If it ever does, that is the bug this test exists to catch.
    assert result.error is None, result.error

    assert result.details["count"] == 3
    assert result.details["plausible_count"] == 2
    assert result.value == pytest.approx(66.67, 0.01)


class TestTheMetricDoesNotTouchTheNetworkByDefault:
    """It is the only metric in heldtospec that opens a connection, and the
    addresses come out of the file being validated.

    A run over an untrusted file could be pointed at anything reachable from
    wherever heldtospec happens to be running - a cloud instance-metadata endpoint,
    an internal admin service - and `allow_redirects=True` meant one public URL
    could forward the request somewhere private. It was also unbounded and
    sequential: 10,000 rows at the five-second timeout is over thirteen hours.
    """

    @staticmethod
    def _server():
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer

        hits = []

        class Handler(BaseHTTPRequestHandler):
            def do_HEAD(self):
                hits.append(self.path)
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server, server.server_address[1], hits

    def _frame(self, port, count=3, prefix="x"):
        return pl.LazyFrame(
            {
                "sources": [
                    [f"http://127.0.0.1:{port}/{prefix}{i}" for i in range(count)]
                ]
            }
        )

    def test_nothing_is_fetched_without_allow_network(self):
        server, port, hits = self._server()
        try:
            result = ResearchSourceUrlValidity()(self._frame(port))
            assert hits == []
            assert result.value is None
            assert "allow_network" in result.error
        finally:
            server.shutdown()
            server.server_close()

    def test_the_error_says_how_to_enable_it(self):
        server, port, hits = self._server()
        try:
            error = ResearchSourceUrlValidity()(self._frame(port)).error
            assert "allow_network: true" in error
        finally:
            server.shutdown()
            server.server_close()

    def test_a_private_address_is_refused_even_with_allow_network(self):
        """The SSRF guard: loopback, link-local and private ranges."""
        server, port, hits = self._server()
        try:
            result = ResearchSourceUrlValidity()(self._frame(port), allow_network=True)
            assert hits == []
            assert result.details["skipped_count"] == 3
        finally:
            server.shutdown()
            server.server_close()

    def test_allow_private_hosts_opens_it_deliberately(self):
        server, port, hits = self._server()
        try:
            result = ResearchSourceUrlValidity()(
                self._frame(port), allow_network=True, allow_private_hosts=True
            )
            assert len(hits) == 3
            assert result.details["checked_count"] == 3
            assert result.value == 100.0
        finally:
            server.shutdown()
            server.server_close()

    def test_the_number_of_requests_is_capped(self):
        server, port, hits = self._server()
        try:
            result = ResearchSourceUrlValidity()(
                self._frame(port, count=250),
                allow_network=True,
                allow_private_hosts=True,
            )
            assert len(hits) == 100
            assert result.details["total_count"] == 250
            assert result.details["truncated"] is True
        finally:
            server.shutdown()
            server.server_close()

    def test_the_cap_is_configurable_and_not_silent(self):
        server, port, hits = self._server()
        try:
            result = ResearchSourceUrlValidity()(
                self._frame(port, count=20),
                allow_network=True,
                allow_private_hosts=True,
                max_urls=5,
            )
            assert len(hits) == 5
            assert result.details["truncated"] is True
            assert result.details["total_count"] == 20
        finally:
            server.shutdown()
            server.server_close()

    def test_a_short_column_is_not_marked_truncated(self):
        """The case that must stay quiet."""
        server, port, hits = self._server()
        try:
            result = ResearchSourceUrlValidity()(
                self._frame(port, count=3), allow_network=True, allow_private_hosts=True
            )
            assert result.details["truncated"] is False
            assert result.details["total_count"] == 3
        finally:
            server.shutdown()
            server.server_close()

    def test_redirects_are_not_followed(self):
        """One public URL could otherwise forward the request inside."""
        with patch("requests.head") as mock_head:
            mock_head.return_value = MagicMock(status_code=200)
            ResearchSourceUrlValidity()(
                pl.LazyFrame({"sources": ["http://example.com/a"]}),
                allow_network=True,
                allow_private_hosts=True,
            )
        assert mock_head.call_args.kwargs["allow_redirects"] is False

    def test_nothing_checkable_is_not_reported_as_perfect(self):
        """All-malformed used to score 100.0 - "every source valid" about a
        column where nothing was contacted."""
        result = ResearchSourceUrlValidity()(
            pl.LazyFrame({"sources": ["not-a-url", "also/not/a/url"]}),
            allow_network=True,
            allow_private_hosts=True,
        )
        assert result.value is None
        assert result.details["skipped_count"] == 2
        assert "could be checked" in result.error


class TestTheMetricNamesAreConventional:
    def test_the_snake_case_name_is_registered(self):
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_all_metrics

        discover_and_load_all_metrics()
        assert "research_source_url_validity" in get_all_metrics()

    def test_the_old_camel_case_name_still_resolves(self):
        """Removing it outright would be a silent break for existing configs."""
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_all_metrics

        discover_and_load_all_metrics()
        assert "ResearchSourceUrlValidity" in get_all_metrics()

    def test_the_deprecated_name_behaves_the_same(self):
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_all_metrics

        discover_and_load_all_metrics()
        frame = pl.LazyFrame({"sources": ["not-a-url"]})
        old = get_all_metrics()["ResearchSourceUrlValidity"](frame)
        new = get_all_metrics()["research_source_url_validity"](frame)
        assert old.value == new.value
        assert old.error == new.error


class TestTheHallucinationProxyDoesNotClaimAnLlm:
    """Its docstring read "Uses an LLM to check if citation strings seem
    plausible" and it warned about OPENAI_API_KEY, while the implementation is
    a length check and four substrings."""

    def test_the_registered_description_does_not_promise_an_llm(self):
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_metric_metadata

        discover_and_load_all_metrics()
        description = get_metric_metadata(
            "research_source_hallucination_proxy"
        ).description.lower()
        assert "llm" not in description

    def test_the_warning_names_the_heuristic_not_an_api_key(self, caplog):
        import logging

        with caplog.at_level(logging.WARNING):
            ResearchSourceHallucinationProxy()(
                pl.LazyFrame({"citations": ["Journal of Things, Vol 3"]})
            )
        assert "OPENAI_API_KEY" not in caplog.text
        assert "placeholder heuristic" in caplog.text

    def test_the_percentage_is_over_distinct_citations(self):
        """The column is de-duplicated first, so a citation repeated a
        thousand times counts once - `details['basis']` says so."""
        repeated = pl.LazyFrame(
            {"citations": ["Journal of Things, Vol 3"] * 500 + ["x"]}
        )
        result = ResearchSourceHallucinationProxy()(repeated)
        assert result.details["checked_count"] == 2
        assert result.details["basis"] == "distinct_citations"
        assert result.value == pytest.approx(50.0)
