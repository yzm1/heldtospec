"""The --redact-secrets filter must actually redact, and must not break logging.

Two defects:

1. `DEFAULT_PATTERNS` used a locally-defined "strict" pattern covering only
   password/access_key/token. The module also defined KV_PASSWORD_PATTERN
   (which included `secret` and `api_key`) and AWS_SECRET_KEY_PATTERN, but
   neither was ever added to the list. A user who explicitly opted into
   redaction still had `api_key=` and `secret=` written to the log in clear.

2. `record.args` is a dict when the caller uses %(name)s formatting. The filter
   iterated it (yielding keys) and reassigned a tuple, so `getMessage()` then
   raised "TypeError: format requires a mapping" - enabling redaction broke the
   log call outright rather than cleaning it.
"""

import logging
import re

import pytest

from heldtospec.redaction import RedactingFilter, SecretPattern, redact_text

SECRET = "sUp3rS3cr3tV4lue"


@pytest.fixture
def flt():
    return RedactingFilter()


@pytest.mark.parametrize(
    "text",
    [
        f"password={SECRET}",
        f"passwd={SECRET}",
        f"pwd={SECRET}",
        f"secret={SECRET}",
        f"token={SECRET}",
        f"api_key={SECRET}",
        f"apikey={SECRET}",
        f"access_key={SECRET}",
        f"aws_secret_access_key = {SECRET}",
        f"AccountKey={SECRET}",
        f"PASSWORD: {SECRET}",
        f"postgresql://user:{SECRET}@host/db",
    ],
)
def test_secret_is_redacted(flt, text):
    assert SECRET not in flt._redact(text)


def test_non_secret_text_is_preserved(flt):
    """Redaction must not mangle ordinary log lines."""
    text = "Loading file (alias: 'main') from path: 'data/sales.csv'"
    assert flt._redact(text) == text


def test_dict_args_survive_and_are_redacted(flt):
    """%(name)s formatting must keep working - and still be cleaned."""
    record = logging.LogRecord(
        "t",
        logging.INFO,
        "p",
        1,
        "user=%(user)s pw=%(pw)s",
        {"user": "bob", "pw": f"password={SECRET}"},
        None,
    )
    flt.filter(record)

    # The filter formats the message and clears args, so getMessage() must
    # still work and must not re-apply formatting. Previously the dict was
    # replaced by a tuple of its KEYS and getMessage() raised
    # "TypeError: format requires a mapping".
    message = record.getMessage()
    assert "bob" in message
    assert SECRET not in message


def test_tuple_args_still_redacted(flt):
    record = logging.LogRecord(
        "t", logging.INFO, "p", 1, "a=%s b=%s", (f"password={SECRET}", 42), None
    )
    flt.filter(record)
    message = record.getMessage()
    assert SECRET not in message
    assert "42" in message


def test_non_string_args_are_left_alone(flt):
    record = logging.LogRecord("t", logging.INFO, "p", 1, "n=%d", (42,), None)
    flt.filter(record)
    assert record.getMessage() == "n=42"


def test_filter_always_returns_true(flt):
    """A redacting filter must not suppress records."""
    record = logging.LogRecord("t", logging.INFO, "p", 1, "plain", None, None)
    assert flt.filter(record) is True


def test_end_to_end_through_a_handler(caplog):
    """The realistic path: filter attached to a handler."""
    logger = logging.getLogger("heldtospec.test.redaction")
    logger.setLevel(logging.INFO)
    handler = logging.StreamHandler()
    handler.addFilter(RedactingFilter())
    logger.addHandler(handler)
    try:
        with caplog.at_level(logging.INFO, logger="heldtospec.test.redaction"):
            logger.info("connecting with password=%s", SECRET)
        # The filter mutates the record, so the captured message is redacted.
        assert SECRET not in caplog.text
    finally:
        logger.removeHandler(handler)


# The tests above assert that the secret is *gone*. Mutation testing showed
# that is only half the contract, and the weaker half: `redact_text` was
# replaced with one that returns a bare "[REDACTED]" for any input, and with
# one that drops the key name, and all 50 tests across the five files touching
# redaction still passed. Redaction that eats the surrounding line technically
# leaks nothing and makes the log useless -- "password=[REDACTED]" is
# actionable, "[REDACTED]" is not. The tests below assert the whole output
# rather than an absence, so the useful half of the behaviour is held too.


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # The key name survives, so the reader knows *what* was redacted.
        (f"password={SECRET}", "password=[REDACTED]"),
        (f"api_key: {SECRET}, next=ok", "api_key: [REDACTED], next=ok"),
        # In a URI the credential goes and everything needed to identify the
        # connection -- scheme, user, host, port, database -- stays.
        (
            f"postgresql://user:{SECRET}@host:5432/db",
            "postgresql://user:[REDACTED]@host:5432/db",
        ),
        # The whole value is the credential here, and the key name still stays.
        (
            f"webhook_url=https://hooks.slack.com/services/{SECRET}",
            "webhook_url=[REDACTED]",
        ),
    ],
)
def test_redaction_keeps_the_context_around_the_secret(text, expected):
    assert redact_text(text) == expected


def test_caller_supplied_patterns_are_used_instead_of_the_defaults():
    """The `patterns` argument was accepted and never exercised by a test.

    Both `redact_text` and `RedactingFilter` take one, and a version that
    ignored it and always used `DEFAULT_PATTERNS` passed the entire suite.
    """
    only_tickets = [
        SecretPattern("TICKET", re.compile(r"(?P<prefix>ticket=)(?P<secret>\w+)"))
    ]

    # The custom pattern is applied...
    assert redact_text("ticket=abc123", only_tickets) == "ticket=[REDACTED]"
    # ...and the defaults it replaced are not, or the argument means nothing.
    assert redact_text(f"password={SECRET}", only_tickets) == f"password={SECRET}"

    assert RedactingFilter(only_tickets)._redact("ticket=abc123") == "ticket=[REDACTED]"


def test_a_pattern_without_named_groups_replaces_the_whole_match():
    """`redact_text` has two branches; only the named-group one was reached.

    `DEFAULT_PATTERNS` both name `prefix`/`secret`, so nothing exercised the
    fallback -- replacing its body with `text = None` survived mutation. It is
    reachable through the public API by any caller supplying a plain pattern.
    """
    plain = [SecretPattern("DIGITS", re.compile(r"\d+"))]
    assert redact_text("order 12345 shipped", plain) == "order [REDACTED] shipped"


def test_a_custom_replacement_string_is_honoured():
    """`SecretPattern.replacement` defaults to "[REDACTED]" and is overridable."""
    starred = [
        SecretPattern(
            "PW", re.compile(r"(?P<prefix>pw=)(?P<secret>\w+)"), replacement="***"
        )
    ]
    assert redact_text("pw=hunter2", starred) == "pw=***"


def test_an_optional_prefix_group_that_does_not_match_contributes_nothing():
    """Regression: a non-participating group rendered the literal "None".

    `groups.get("prefix", "")` only defends against a *missing key*. An
    optional group that is declared but did not match is present with the
    value None, so the default never fired and "None" was written into the
    redacted text: "bare hunter2 here" became "bare None[REDACTED] here".
    """
    optional = [
        SecretPattern("OPT", re.compile(r"(?P<prefix>tag:)?(?P<secret>s3cr3t)"))
    ]
    assert redact_text("bare s3cr3t here", optional) == "bare [REDACTED] here"
    assert redact_text("tag:s3cr3t here", optional) == "tag:[REDACTED] here"


def test_the_filter_redacts_in_place_and_keeps_the_rest_of_the_message(flt):
    """The no-args path is the common case and was only tested for absence.

    Replacing its body with `record.msg = None` survived mutation: every
    assertion about it checked that the secret was gone, which a discarded
    message satisfies.
    """
    record = logging.LogRecord(
        "n",
        logging.INFO,
        "p",
        1,
        f"connecting to db with password={SECRET}",
        None,
        None,
    )
    assert flt.filter(record) is True
    assert record.getMessage() == "connecting to db with password=[REDACTED]"


def test_a_malformed_format_string_keeps_the_record_and_redacts_what_it_can(flt):
    """A format string the args cannot satisfy must not cost us the record.

    `getMessage()` raises, and the filter falls back to redacting `record.msg`
    alone and returning True. Both halves matter and neither was held: mutants
    returning False (dropping the record) and setting `record.msg = None`
    survived.
    """
    record = logging.LogRecord(
        "n", logging.INFO, "p", 1, f"bad %(missing)s fmt password={SECRET}", None, None
    )
    record.args = {"unrelated": 1}

    assert flt.filter(record) is True
    assert record.msg == "bad %(missing)s fmt password=[REDACTED]"
    # The args are deliberately left in place on this path -- the message was
    # never successfully formatted, so clearing them would discard data.
    assert record.args == {"unrelated": 1}
