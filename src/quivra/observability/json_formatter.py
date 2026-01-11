import json
import logging
import time
from datetime import datetime
from typing import Any


class QuivraJsonFormatter(logging.Formatter):
    """
    Formatter that outputs JSON strings for logs.
    Ideal for structured logging ingestion (ELK, Splunk, Datadog).
    """

    def format(self, record: logging.LogRecord) -> str:
        # 1. Base standard fields
        log_entry: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created).isoformat(),
            "level": record.levelname,
            "name": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "funcName": record.funcName,
            "lineNo": record.lineno,
        }

        # 2. Add exception info if present
        if record.exc_info:
            # Format exception into text
            if not record.exc_text:
                record.exc_text = self.formatException(record.exc_info)
            log_entry["exception"] = record.exc_text

        # 3. Add context/extra fields
        # By default, logging.Logger.makeRecord merges extra dict into the record.__dict__
        # We need to extract them. To avoid dumping implementation details (like 'msg', 'args', 'filename'),
        # we can define a list of restricted keys or just include what we know is safe/extra.
        # A common pattern is to just assume anything not standard is extra.
        # But efficiently detecting "extra" in stdlib logging is tricky because they are flattened.

        # Simple approach: Check for specific quivra context if we add it later
        # For now, we rely on the specific `extra` fields passed being available
        # as attributes on the record.
        # Example: logger.info("msg", extra={"user_id": 123}) -> record.user_id = 123

        # We can implement a filter or just allow everything that is NOT a standard attribute.
        # Standard attributes: https://docs.python.org/3/library/logging.html#logrecord-attributes

        RESERVED_ATTRS = {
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
            "module",
            "msecs",
            "message",
            "msg",
            "name",
            "pathname",
            "process",
            "processName",
            "relativeCreated",
            "stack_info",
            "thread",
            "threadName",
            "taskName",
        }

        for key, value in record.__dict__.items():
            if key not in RESERVED_ATTRS and key not in log_entry:
                # Attempt to serialize to ensure JSON safety?
                # Or just let json.dumps handle/fail it?
                # We'll trust json.dumps to handle basic types, otherwise we might need a default kwarg.
                log_entry[key] = value

        return json.dumps(log_entry, default=str)
