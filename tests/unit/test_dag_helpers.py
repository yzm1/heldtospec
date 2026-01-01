import pytest

from quivra.dag import _split_join_key  # Use quivra path
from quivra.errors import ConfigError


def test_split_join_key_valid():
    assert _split_join_key("alias.column", "Left") == ("alias", "column")
    assert _split_join_key("alias.column_with.dots", "Right") == (
        "alias",
        "column_with.dots",
    )


def test_split_join_key_invalid():
    with pytest.raises(ConfigError, match="must be 'alias.column'"):
        _split_join_key("alias_column", "Left")
    with pytest.raises(ConfigError, match="must be 'alias.column'"):
        _split_join_key("alias.", "Right")
    with pytest.raises(ConfigError, match="must be 'alias.column'"):
        _split_join_key(".column", "Left")
    with pytest.raises(ConfigError, match="non-empty"):
        _split_join_key("alias.", "Right")  # Check non-empty parts
    with pytest.raises(ConfigError, match="non-empty"):
        _split_join_key(".col", "Left")
