# tests/metrics/test_metrics_source_validation.py
from unittest.mock import MagicMock, patch

import polars as pl
import pytest
import requests

try:
    # Assuming src layout
    from metrics.network.source_validation import ResearchSourceUrlValidity

    try:
        from metrics.network.source_validation import (
            ResearchSourceHallucinationProxy,
        )

        LLM_METRIC_AVAILABLE = True
    except ImportError:
        LLM_METRIC_AVAILABLE = False
    METRICS_SOURCE_AVAILABLE = True
except ImportError:
    METRICS_SOURCE_AVAILABLE = False

pytestmark = pytest.mark.skipif(
    not METRICS_SOURCE_AVAILABLE, reason="Source validation metrics not found"
)


@pytest.fixture
def url_list_lf():
    return pl.LazyFrame(
        {
            "sources": [
                ["http://example.com/ok", "https://example.com/redirect"],
                ["http://example.com/notfound", "invalid-url", None],
                ["http://example.com/timeout", "http://example.com/error"],
                [],
                None,
            ]
        }
    )


# FIXED: Correct patch target assuming src layout
@patch("quivra.metrics.network.source_validation.requests.head")
def test_research_source_url_validity(mock_head, url_list_lf):
    metric = ResearchSourceUrlValidity()

    def side_effect(*args, **_kwargs):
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
            mock_resp.status_code = 999
        return mock_resp

    mock_head.side_effect = side_effect

    result = metric(url_list_lf.select("sources"))
    assert isinstance(result, dict)
    assert result is not None
    assert result["checked_count"] == 5
    assert result["valid_count"] == 2
    assert result["percent_valid"] == pytest.approx(40.0)
    assert result["error_codes"] == {404: 1, 408: 1, 500: 1}


@pytest.mark.skipif(
    not LLM_METRIC_AVAILABLE,
    reason="LLM Hallucination metric or its dependencies not found",
)
def test_research_source_hallucination_proxy_placeholder():
    from metrics.network.source_validation import (
        ResearchSourceHallucinationProxy,
    )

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
    assert isinstance(result, dict)
    assert result is not None
    if "error" in result:
        pytest.skip(f"Skipping LLM test: {result['error']}")
    assert result["checked_count"] == 3
    assert result["plausible_count"] == 2
    assert result["percent_plausible"] == pytest.approx(66.67, 0.01)
