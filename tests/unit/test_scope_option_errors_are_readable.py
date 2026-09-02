"""A bad `scope_options` must read like a config error, not a stack dump.

The message interpolated the raw pydantic `ValidationError`:

    Invalid 'scope_options' for 'grouped' (alias of 'per_group') scope in task
    't'. Details: 2 validation errors for GroupedColumnIterativeScopeOptions
    group_by
      Field required [type=missing, input_value={}, input_type=dict]

Three things there are for whoever wrote the scope, not whoever wrote the
config: the options model's class name, the error count, and pydantic's
type/input triple. The one useful word, `group_by`, is buried in the middle.

Config errors elsewhere are rendered `key: reason` by
`_format_validation_error`. This is the same kind of error and now reads the
same way, plus the list of options the scope accepts -- because knowing that
`group_by` is required does not tell you what else you may set.
"""

from __future__ import annotations

import pytest

from heldtospec.errors import ConfigError
from heldtospec.scopes.strategies import ALL_SCOPES, get_scope


def _options_error(scope_name: str, options: dict) -> str:
    scope = get_scope(scope_name)
    with pytest.raises(ConfigError) as caught:
        scope._parse_and_validate_options_structure(
            options, "t", configured_scope=scope_name
        )
    return str(caught.value)


def test_a_missing_option_is_named_without_pydantic_noise():
    message = _options_error("grouped", {})

    assert "group_by: Field required" in message, message
    for noise in ("validation errors for", "[type=missing", "input_type=dict"):
        assert noise not in message, f"pydantic internals leaked: {message}"


def test_the_scope_the_user_wrote_is_named():
    """`grouped` is an alias of `per_group`; someone grepping their config for
    the name in the error has to find it."""
    message = _options_error("grouped", {})

    assert "'grouped'" in message
    assert "per_group" in message, "the canonical name is what the docs index on"


def test_the_accepted_options_are_listed():
    """Knowing one option is required does not say what else may be set."""
    message = _options_error("grouped", {})

    assert "Valid options for this scope:" in message
    for option in ("group_by", "order_by", "columns", "exclude_columns"):
        assert option in message, message


def test_an_unknown_option_is_named_too():
    message = _options_error(
        "grouped", {"group_by": "g", "order_by": "n", "typo_option": 1}
    )

    assert "typo_option: Extra inputs are not permitted" in message, message


def test_a_wrong_type_says_what_was_wanted():
    """The message has to be enough to fix the config from.

    `group_by` takes a column name, not a list of them; without this the
    reader sees only that something is invalid.
    """
    message = _options_error("grouped", {"group_by": ["g"], "order_by": "n"})

    assert "group_by: Input should be a valid string" in message, message


def test_valid_options_still_parse():
    """The rendering change must not swallow a config that is fine."""
    scope = get_scope("grouped")
    parsed = scope._parse_and_validate_options_structure(
        {"group_by": "g", "order_by": "n"}, "t", configured_scope="grouped"
    )
    assert parsed.group_by == "g"


def test_every_registered_scope_reports_its_options(monkeypatch):
    """Derived rather than listed: a scope added later is covered.

    Scopes needing no options parse `{}` cleanly and are skipped; the rest must
    all produce the readable form.
    """
    checked = 0
    for name in sorted(ALL_SCOPES):
        scope = get_scope(name)
        try:
            scope._parse_and_validate_options_structure({}, "t", configured_scope=name)
        except ConfigError as error:
            message = str(error)
            assert "Valid options for this scope:" in message, f"{name}: {message}"
            assert "validation errors for" not in message, f"{name}: {message}"
            checked += 1
    assert checked >= 5, f"only {checked} scopes required options; expected more"
