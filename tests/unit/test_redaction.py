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

import pytest

from lydite.redaction import RedactingFilter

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
    logger = logging.getLogger("lydite.test.redaction")
    logger.setLevel(logging.INFO)
    handler = logging.StreamHandler()
    handler.addFilter(RedactingFilter())
    logger.addHandler(handler)
    try:
        with caplog.at_level(logging.INFO, logger="lydite.test.redaction"):
            logger.info("connecting with password=%s", SECRET)
        # The filter mutates the record, so the captured message is redacted.
        assert SECRET not in caplog.text
    finally:
        logger.removeHandler(handler)
