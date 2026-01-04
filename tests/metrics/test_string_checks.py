import polars as pl
import pytest

from metrics.string_checks import (
    encoding_check,
    json_parseable,
    phone_format,
    uuid_format,
)


def test_phone_format():
    # US
    df_us = pl.LazyFrame(
        {
            "p": [
                "123-456-7890",  # OK
                "(123) 456-7890",  # OK
                "+1 123 456 7890",  # OK
                "1234567890",  # OK
                "123-456-789",  # Fail (too short)
                "abc-def-ghij",  # Fail
            ]
        }
    )

    result = phone_format(df_us, country="US")
    assert result.value == pytest.approx(66.66666666666666)  # 4/6

    # Generic
    df_gen = pl.LazyFrame(
        {
            "p": [
                "+1234567890",  # OK
                "1234567",  # OK (min 7)
                "123",  # Fail
            ]
        }
    )
    result = phone_format(df_gen, country="Generic")
    assert result.value == pytest.approx(66.66666666666666)  # 2/3


def test_uuid_format():
    df = pl.LazyFrame(
        {
            "uuid": [
                "123e4567-e89b-12d3-a456-426614174000",  # Invalid v4 (version digit is 1)
                "f47ac10b-58cc-4372-a567-0e02b2c3d479",  # Valid v4
                "not-a-uuid",
                None,
            ]
        }
    )
    # 1 valid v4 out of 3 non-nulls. 33.3%
    result = uuid_format(df, version=4)
    assert result.value == pytest.approx(33.333333)


def test_json_parseable():
    df = pl.LazyFrame(
        {
            "json": [
                '{"a": 1}',  # Valid
                "[1, 2, 3]",  # Valid
                '{"a": 1',  # Invalid
                "not json",  # Invalid
                None,
            ]
        }
    )
    # 2 valid out of 4 non-nulls. 50%
    result = json_parseable(df)
    assert result.value == 50.0
