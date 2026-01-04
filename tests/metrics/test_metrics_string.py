import polars as pl
import pytest

from metrics.string_checks import EmailFormatCheck, UrlFormatCheck


def test_email_format_check():
    metric = EmailFormatCheck()

    # Case 1: All valid
    df1 = pl.LazyFrame({"email": ["test@example.com", "user.name@domain.co.uk"]})
    assert metric(df1).value == 1.0

    # Case 2: None valid
    df2 = pl.LazyFrame({"email": ["invalid", "test@"]})
    assert metric(df2).value == 0.0

    # Case 3: Mixed
    df3 = pl.LazyFrame({"email": ["valid@example.com", "invalid"]})
    assert metric(df3).value == 0.5

    # Case 4: With nulls
    df4 = pl.LazyFrame({"email": ["valid@example.com", None]})
    assert metric(df4).value == 1.0

    # Case 5: Empty
    df5 = pl.LazyFrame({"email": []}, schema={"email": pl.String})
    assert metric(df5).value == 1.0


def test_url_format_check():
    metric = UrlFormatCheck()

    # Case 1: Valid URLs
    df1 = pl.LazyFrame({"url": ["http://example.com", "https://sub.domain.org/path"]})
    assert metric(df1).value == 1.0

    # Case 2: Invalid URLs
    df2 = pl.LazyFrame({"url": ["ftp://example.com", "example.com", "http:/broken"]})
    assert metric(df2).value == 0.0

    # Case 3: Mixed
    df3 = pl.LazyFrame({"url": ["https://valid.com", "invalid"]})
    assert metric(df3).value == 0.5

