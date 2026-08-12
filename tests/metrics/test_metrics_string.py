import polars as pl
import pytest

from quivra.metrics.string_checks import (
    EmailFormatCheck,
    EncodingCheck,
    JsonParseableCheck,
    PhoneFormatCheck,
    UrlFormatCheck,
    UuidFormatCheck,
)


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

def test_uuid_format_check():
    metric = UuidFormatCheck()

    valid_uuid = "123e4567-e89b-42d3-a456-426614174000"  # v4
    # invalid_uuid = "123e4567-e89b-12d3-a456-426614174000" # v1 (not v4 per regex?)

    df1 = pl.LazyFrame({"uuid": [valid_uuid]})
    assert metric(df1).value == 1.0

    df2 = pl.LazyFrame({"uuid": ["invalid-uuid", "12345"]})
    assert metric(df2).value == 0.0


def test_json_parseable_check():
    metric = JsonParseableCheck()

    df1 = pl.LazyFrame({"json": ['{"a": 1}', '[1, 2, 3]']})
    assert metric(df1).value == 1.0

    df2 = pl.LazyFrame({"json": ['{invalid}', 'not json']})
    assert metric(df2).value == 0.0

    df3 = pl.LazyFrame({"json": ['{"a": 1}', 'invalid']})
    assert metric(df3).value == 0.5


def test_phone_format_check():
    # Generic
    metric_gen = PhoneFormatCheck()
    df1 = pl.LazyFrame({"phone": ["+1-555-555-5555", "5555555555"]})
    assert metric_gen(df1).value == 1.0

    # US
    metric_us = PhoneFormatCheck(country="US")
    df2 = pl.LazyFrame({"phone": ["(555) 555-5555", "555-555-5555", "+15555555555"]})
    assert metric_us(df2).value == 1.0

    df3 = pl.LazyFrame({"phone": ["123", "invalid"]})
    assert metric_us(df3).value == 0.0

def test_encoding_check():
    metric = EncodingCheck()

    # Case 1: Valid UTF-8
    df1 = pl.LazyFrame({"text": ["hello", "world", "café"]})
    assert metric(df1).value == 1.0

    # Case 2: With replacement char
    # \ufffd is the replacement char
    df2 = pl.LazyFrame({"text": ["hello", "bad\ufffdencoding"]})
    assert metric(df2).value == 0.5

    # Case 3: All bad
    df3 = pl.LazyFrame({"text": ["\ufffd", "\ufffd\ufffd"]})
    assert metric(df3).value == 0.0
