import polars as pl
import pytest

from metrics.string_checks import encoding_check, json_parseable, uuid_format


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

def test_encoding_check():
    # \uFFFD is the replacement character
    df = pl.LazyFrame({"a": ["valid", "invalid\uFFFD", "also valid", None]})
    
    # 3 non-nulls.
    # 1 invalid.
    # 2 valid.
    # Result = 2/3 = 66.66%
    
    result = encoding_check(df)
    assert result.value == pytest.approx(66.66666666666666)
    
    df_all_valid = pl.LazyFrame({"a": ["valid", "valid2"]})
    assert encoding_check(df_all_valid).value == 100.0
    
    df_all_invalid = pl.LazyFrame({"a": ["\uFFFD", "\uFFFD"]})
    assert encoding_check(df_all_invalid).value == 0.0
