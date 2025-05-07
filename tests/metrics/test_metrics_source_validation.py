# tests/metrics/test_metrics_source_validation.py
from unittest.mock import MagicMock, patch

import polars as pl
import pytest
import requests  # FIXED: Added import for requests.exceptions

# FIXED: Corrected import path assuming src layout
try:
    from metrics.network.source_validation import (
        ResearchSourceUrlValidity,  # , ResearchSourceHallucinationProxy
    )

    METRICS_SOURCE_AVAILABLE = True
except ImportError:
    METRICS_SOURCE_AVAILABLE = False

pytestmark = pytest.mark.skipif(
    not METRICS_SOURCE_AVAILABLE, reason="Source validation metrics not found"
)


@pytest.fixture
def url_list_lf():
    # Frame with a list column named 'sources'
    return pl.LazyFrame(
        {
            "sources": [
                ["http://example.com/ok", "https://example.com/redirect"],
                ["http://example.com/notfound", "invalid-url", None],
                ["http://example.com/timeout", "http://example.com/error"],
                [],  # Empty list
                None,  # Null list
            ]
        }
    )


# Patch where requests is used (adjust path if metric moved)
@patch("quivra.metrics.network.source_validation.requests.head")
def test_research_source_url_validity(mock_head, url_list_lf):
    metric = ResearchSourceUrlValidity()

    def side_effect(*args, **_kwargs):  # FIXED: Mark kwargs as unused
        url = args[0]
        mock_resp = MagicMock()
        if url == "http://example.com/ok":
            mock_resp.status_code = 200
        elif url == "https://example.com/redirect":
            mock_resp.status_code = 302
        elif url == "http://example.com/notfound":
            mock_resp.status_code = 404
        elif url == "http://example.com/error":
            mock_resp.status_code = 500
        elif url == "http://example.com/timeout":
            raise requests.exceptions.Timeout("Simulated timeout")
        else:
            mock_resp.status_code = 999  # Should not happen
        return mock_resp

    mock_head.side_effect = side_effect

    # Pass the LazyFrame selecting the specific column the metric expects
    result = metric(url_list_lf.select("sources"))

    assert isinstance(result, dict)
    # FIXED: Check result is not None before subscripting
    assert result is not None
    assert result["checked_count"] == 5
    assert result["valid_count"] == 2
    assert result["percent_valid"] == pytest.approx(40.0)
    assert result["error_codes"] == {404: 1, 408: 1, 500: 1}


def test_research_source_hallucination_proxy_placeholder():
    # FIXED: Corrected import path check
    try:
        from metrics.network.source_validation import (
            ResearchSourceHallucinationProxy,
        )
    except ImportError:
        pytest.skip("Hallucination metric not found")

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
    result = metric(df.select("citations"))  # Select column
    assert isinstance(result, dict)
    # FIXED: Check result is not None before subscripting
    assert result is not None
    assert result["checked_count"] == 3
    assert result["plausible_count"] == 2
    assert result["percent_plausible"] == pytest.approx(66.67, 0.01)
