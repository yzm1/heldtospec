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

from quivra.metrics.network.source_validation import (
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

    # Pass the LazyFrame with strings directly to the metric
    result = metric(url_string_lf)  # Metric should handle non-list input now

    # Updated for MetricResult
    assert result.value is not None
    # Original list has 7 items, None is filtered, 'invalid-url' is skipped by _check_url_status
    # So URLs checked are: ok, redirect, notfound, timeout, error -> 5 checks
    # FIXED: Update assertion to match expected logic (6 URLs are passed after filter(is_not_null))
    assert (
        result.details["checked_count"] == 6
    )  # ok, redirect, notfound, invalid-url, timeout, error

    # Valid: ok, redirect -> 2
    assert result.details["valid_count"] == 2

    # Invalid: notfound (404), error (500), timeout (Exception), invalid-url (Exception) -> 4
    assert result.details["invalid_count"] == 4

    # Score: 2 / 6 * 100 = 33.33
    assert result.value == pytest.approx(33.33, abs=0.1)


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

    # Updated for MetricResult
    if result.error:
        pytest.skip(f"Skipping LLM test: {result.error}")

    assert result.details["count"] == 3
    assert result.details["plausible_count"] == 2
    assert result.value == pytest.approx(66.67, 0.01)
