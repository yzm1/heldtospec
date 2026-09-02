"""`HELDTOSPEC_LOG_FORMAT=json` must emit one shape, whatever the entry point.

There were two JSON log formatters. `heldtospec.log.JSONFormatter` was used when
the library configured logging; `observability.HeldToSpecJsonFormatter` was used
by the CLI. They disagreed:

    library:  timestamp  level  logger  message  module  function  line
    CLI:      timestamp  level  name    message  module  funcName  lineNo

and the library's timestamp was `datetime.fromtimestamp(record.created)` --
the host's local time with no zone, so one instant produced a different
string on every machine. `HeldToSpecJsonFormatter`'s own docstring documents
fixing exactly that bug, which is how the duplication is known to be an
accident rather than a decision: the fix was applied to one copy.

A log shipper parsing `funcName` got nothing from a library-configured run,
and could not order a fleet's lines against each other.

`heldtospec.log.JSONFormatter` was reached by nothing outside its own module and
was never exported, so it is gone. Both paths now construct
`HeldToSpecJsonFormatter`, and the last test here asserts that -- the divergence
was invisible precisely because each formatter worked correctly on its own.
"""

import json
import logging
from pathlib import Path

import pytest

from heldtospec.log import correlation_scope
from heldtospec.observability.json_formatter import HeldToSpecJsonFormatter
from heldtospec.redaction import RedactingFilter

REPO_ROOT = Path(__file__).resolve().parents[2]


def _record(message: str = "loading source", **kwargs) -> logging.LogRecord:
    record = logging.LogRecord(
        name="heldtospec.test",
        level=logging.INFO,
        pathname="/src/heldtospec/thing.py",
        lineno=42,
        msg=message,
        args=kwargs.pop("args", None),
        exc_info=kwargs.pop("exc_info", None),
        # `logging` fills this in from the caller's frame; a hand-built record
        # leaves it None, which would make an assertion on it test nothing.
        func="load_source",
    )
    for key, value in kwargs.items():
        setattr(record, key, value)
    return record


def test_the_output_is_valid_json_with_the_documented_fields():
    payload = json.loads(HeldToSpecJsonFormatter().format(_record()))

    assert payload["message"] == "loading source"
    assert payload["level"] == "INFO"
    assert payload["name"] == "heldtospec.test"
    assert payload["lineNo"] == 42
    assert payload["module"] == "thing"
    assert payload["funcName"] == "load_source"


def test_the_timestamp_carries_a_zone():
    """The bug that was fixed in one copy and left in the other.

    A naive local timestamp makes one instant render differently on every
    machine, and every ingestion target either wants an offset or assumes UTC.
    """
    payload = json.loads(HeldToSpecJsonFormatter().format(_record()))

    assert payload["timestamp"].endswith("+00:00")


def test_percent_style_arguments_are_formatted_into_the_message():
    """`getMessage()`, not `msg` -- otherwise the log shows the placeholder."""
    payload = json.loads(
        HeldToSpecJsonFormatter().format(_record("loaded %s rows", args=(5,)))
    )

    assert payload["message"] == "loaded 5 rows"


def test_a_correlation_id_appears_only_inside_its_scope():
    formatter = HeldToSpecJsonFormatter()

    with correlation_scope("run-123"):
        inside = json.loads(formatter.format(_record()))
    outside = json.loads(formatter.format(_record()))

    assert inside["correlation_id"] == "run-123"
    # Absent rather than null: a line claiming a correlation it does not have
    # is worse than one that says nothing.
    assert "correlation_id" not in outside


def test_nested_scopes_restore_the_outer_id():
    formatter = HeldToSpecJsonFormatter()

    with correlation_scope("outer"):
        with correlation_scope("inner"):
            inner = json.loads(formatter.format(_record()))
        after = json.loads(formatter.format(_record()))

    assert inner["correlation_id"] == "inner"
    assert after["correlation_id"] == "outer"


def test_an_exception_is_rendered_into_the_payload():
    import sys

    try:
        raise ValueError("source unreachable")
    except ValueError:
        record = _record("load failed", exc_info=sys.exc_info())

    payload = json.loads(HeldToSpecJsonFormatter().format(record))

    assert "ValueError: source unreachable" in payload["exception"]
    assert "Traceback" in payload["exception"]


def test_extra_fields_are_emitted_and_stdlib_attributes_are_not():
    record = _record(dataset="orders", rows=1000)

    payload = json.loads(HeldToSpecJsonFormatter().format(record))

    assert payload["dataset"] == "orders"
    assert payload["rows"] == 1000
    # A record attribute the stdlib owns must not leak through as if it were
    # user data; that is what RESERVED_ATTRS is for.
    assert "pathname" not in payload
    assert "levelno" not in payload


@pytest.mark.parametrize(
    "message",
    [
        "connecting with password=sUp3rS3cr3t",
        "postgresql://user:sUp3rS3cr3t@host/db",
        "webhook_url=https://hooks.slack.com/services/sUp3rS3cr3t",
    ],
)
def test_redaction_and_json_formatting_compose(message):
    """Two mechanisms rewrite the record; nothing asserted they work together.

    `RedactingFilter` edits `record.msg` before emission, `HeldToSpecJsonFormatter`
    reads `getMessage()` at emission. A secret surviving into a structured log
    is the same defect as one surviving into a plain log, and structured logs
    are the ones most likely to be shipped somewhere central and retained.
    """
    record = _record(message)
    assert RedactingFilter().filter(record) is True

    payload = json.loads(HeldToSpecJsonFormatter().format(record))

    assert "sUp3rS3cr3t" not in json.dumps(payload)
    assert "[REDACTED]" in payload["message"]


def test_both_entry_points_construct_the_same_formatter():
    """The guard for the defect above.

    Each formatter worked correctly in isolation, so no behavioural test
    failed -- only a reader comparing two files would have noticed. This
    compares them, by asserting that the only JSON formatter either path names
    is the shared one.
    """
    sources = {
        name: (REPO_ROOT / "src" / "heldtospec" / name).read_text(encoding="utf-8")
        for name in ("log.py", "cli/log.py")
    }

    for name, source in sources.items():
        assert "HeldToSpecJsonFormatter()" in source, (
            f"{name} no longer constructs the shared JSON formatter"
        )
        assert "class JSONFormatter" not in source, (
            f"{name} defines a second JSON log formatter. There was one before, "
            "it disagreed with this one on every field name, and nothing failed."
        )
