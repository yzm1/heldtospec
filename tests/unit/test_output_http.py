"""Unit tests for the generic webhook (HttpOutput) output plugin."""

from unittest.mock import Mock, patch

import polars as pl
import pytest

from heldtospec.output.plugins import HttpOutput


class MockValidationResult:
    def __init__(self, passed=True, df=None, violations=None, metadata=None):
        self.passed = passed
        self.results = (
            df
            if df is not None
            else pl.DataFrame({"metric": ["row_count"], "value": [100.0]})
        )
        self.violations = violations or []
        self.metadata = metadata or {}


@pytest.fixture
def result():
    return MockValidationResult()


def test_write_requires_url(result):
    with pytest.raises(ValueError, match="url"):
        HttpOutput().write(result, {})


@patch("requests.request")
def test_write_success_posts_payload(mock_request, result):
    mock_request.return_value = Mock(status_code=200, raise_for_status=Mock())

    # Regression test: write() used to end with a stray `console.print(table)`
    # referencing an undefined `table` variable, raising NameError on every call.
    HttpOutput().write(result, {"url": "https://example.com/webhook"})

    assert mock_request.called
    args, kwargs = mock_request.call_args
    assert args[0] == "POST"
    assert args[1] == "https://example.com/webhook"
    assert kwargs["json"]["passed"] is True


@patch("requests.request", side_effect=RuntimeError("boom"))
def test_write_handles_request_failure_without_raising(mock_request, result):
    # Should log/print the failure, not propagate, and must not hit the
    # stray `table` reference either.
    HttpOutput().write(result, {"url": "https://example.com/webhook"})
    assert mock_request.called
