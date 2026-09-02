import json
import logging
from datetime import datetime, timezone
from typing import Any

from .context import correlation_id

# Every attribute the stdlib puts on a LogRecord, plus the two `Formatter`
# adds during formatting (`asctime`, `message`). Anything on the record that is
# *not* here came from a caller's `extra={...}` and is emitted as a field.
#
# Checked against a real record rather than assumed: on Python 3.13 this set
# covers `LogRecord.__dict__` exactly, with no attribute leaking through as if
# it were user data. If a future Python adds one (3.12 added `taskName`), it
# will start appearing in the JSON - which is what the test below watches for.
RESERVED_ATTRS = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "message",
        "module",
        "msecs",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "taskName",
        "thread",
        "threadName",
    }
)


class HeldToSpecJsonFormatter(logging.Formatter):
    """
    Formatter that outputs JSON strings for logs.
    Ideal for structured logging ingestion (ELK, Splunk, Datadog).

    Timestamps are UTC and carry an offset. They used to be
    ``datetime.fromtimestamp(record.created)`` - the host's local time with no
    zone at all - so one instant produced three different strings on three
    machines and nothing in the line said which was which::

        TZ=UTC              -> 2026-08-19T12:44:34
        TZ=America/New_York -> 2026-08-19T08:44:34
        TZ=Asia/Tokyo       -> 2026-08-19T21:44:34

    Every ingestion target named above either wants an offset or assumes UTC,
    so logs from a fleet spanning zones could not be ordered against each
    other.
    """

    def format(self, record: logging.LogRecord) -> str:
        # 1. Base standard fields
        log_entry: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(
                record.created, tz=timezone.utc
            ).isoformat(),
            "level": record.levelname,
            "name": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "funcName": record.funcName,
            "lineNo": record.lineno,
        }

        # Emitted only when a `correlation_scope` is active. This used to live
        # on a second, divergent formatter in `heldtospec.log`; see that module's
        # note for why there is now one.
        cid = correlation_id.get()
        if cid:
            log_entry["correlation_id"] = cid

        # 2. Add exception info if present
        if record.exc_info:
            # Format exception into text
            if not record.exc_text:
                record.exc_text = self.formatException(record.exc_info)
            log_entry["exception"] = record.exc_text

        # 3. Add context fields passed as `extra={...}`.
        #
        # `Logger.makeRecord` flattens `extra` into `record.__dict__` alongside
        # the stdlib's own attributes, so there is no way to ask which is
        # which; the only workable rule is "anything not standard". That is
        # what RESERVED_ATTRS above is for, and it is checked against a real
        # record by the tests rather than trusted.
        for key, value in record.__dict__.items():
            if key not in RESERVED_ATTRS and key not in log_entry:
                log_entry[key] = value

        # `default=str` rather than letting json.dumps raise: a formatter that
        # throws takes down the log line it was asked to write, and an object's
        # repr is more use than a lost record.
        return json.dumps(log_entry, default=str)
