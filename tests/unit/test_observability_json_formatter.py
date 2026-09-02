"""A structured log line must say which instant it means.

`HeldToSpecJsonFormatter`'s docstring names ELK, Splunk and Datadog - all of which
either want a UTC offset or assume one. It emitted
`datetime.fromtimestamp(record.created)`: the host's local time, with no zone.
One instant, formatted on three machines::

    TZ=UTC              -> 2026-08-19T12:44:34
    TZ=America/New_York -> 2026-08-19T08:44:34
    TZ=Asia/Tokyo       -> 2026-08-19T21:44:34

Thirteen hours apart, and nothing in the line says which is which, so logs from
a fleet spanning zones could not be ordered against each other. The container
this was found in runs UTC, so the *value* looked right locally - the defect is
visible only by formatting the same record under a different TZ, which is what
the subprocess test below does.

The formatter had no test of any kind before this file.
"""

import json
import logging
import os
import subprocess
import sys

import pytest

FIXED_INSTANT = 1787143474.0  # 2026-08-19T12:44:34+00:00


def _record(**attrs):
    record = logging.LogRecord(
        "heldtospec.test", logging.INFO, "/p/f.py", 10, "hi", (), None
    )
    record.created = FIXED_INSTANT
    for key, value in attrs.items():
        setattr(record, key, value)
    return record


def _formatted(**attrs):
    from heldtospec.observability.json_formatter import HeldToSpecJsonFormatter

    return json.loads(HeldToSpecJsonFormatter().format(_record(**attrs)))


class TestTheTimestampIsUnambiguous:
    def test_it_carries_an_offset(self):
        stamp = _formatted()["timestamp"]
        assert stamp.endswith("+00:00") or stamp.endswith("Z"), stamp

    def test_it_names_the_instant_it_was_given(self):
        assert _formatted()["timestamp"] == "2026-08-19T12:44:34+00:00"

    @pytest.mark.parametrize("tz", ["UTC", "America/New_York", "Asia/Tokyo"])
    def test_the_same_instant_formats_identically_in_every_zone(self, tz):
        """A subprocess, because TZ is read once by the C library at startup -
        setting os.environ mid-process does not reliably move local time."""
        code = (
            "import json, logging\n"
            "from heldtospec.observability.json_formatter import HeldToSpecJsonFormatter\n"
            "r = logging.LogRecord('n', logging.INFO, '/p/f.py', 10, 'm', (), None)\n"
            f"r.created = {FIXED_INSTANT}\n"
            "print(json.loads(HeldToSpecJsonFormatter().format(r))['timestamp'])"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            env={**os.environ, "TZ": tz},
            timeout=300,
        )
        assert result.returncode == 0, result.stderr[-400:]
        assert result.stdout.strip() == "2026-08-19T12:44:34+00:00", (
            f"TZ={tz} produced {result.stdout.strip()}"
        )

    def test_the_zone_probe_can_actually_observe_a_zone_change(self):
        """Guard: if TZ had no effect in this environment the test above would
        pass no matter what the formatter did."""
        code = (
            "import time, datetime\n"
            f"print(datetime.datetime.fromtimestamp({FIXED_INSTANT}).isoformat())"
        )
        seen = set()
        for tz in ("UTC", "Asia/Tokyo"):
            result = subprocess.run(
                [sys.executable, "-c", code],
                capture_output=True,
                text=True,
                env={**os.environ, "TZ": tz},
                timeout=300,
            )
            seen.add(result.stdout.strip())
        assert len(seen) == 2, f"TZ does not move local time here: {seen}"


class TestExtraFieldsAndReservedAttributes:
    def test_an_extra_field_is_emitted(self):
        assert _formatted(user_id=123)["user_id"] == 123

    def test_no_stdlib_attribute_leaks_in_as_user_data(self):
        """The property. RESERVED_ATTRS is a hand-written list of stdlib
        LogRecord attributes, so it is a drift candidate - but measured against
        a real record it currently covers every one. This watches for the day a
        new Python adds another (3.12 added `taskName`)."""
        from heldtospec.observability.json_formatter import RESERVED_ATTRS

        record = _record()
        leaked = sorted(set(record.__dict__) - set(RESERVED_ATTRS))
        assert not leaked, (
            f"stdlib LogRecord attributes not in RESERVED_ATTRS: {leaked} - "
            "they will appear in the JSON as if a caller had passed them"
        )

    def test_only_the_expected_keys_appear_for_a_plain_record(self):
        assert sorted(_formatted()) == [
            "funcName",
            "level",
            "lineNo",
            "message",
            "module",
            "name",
            "timestamp",
        ]

    def test_an_unserialisable_value_does_not_lose_the_log_line(self):
        """`default=str`: a formatter that raises takes the record with it."""
        entry = _formatted(blob=object())
        assert "blob" in entry
        assert isinstance(entry["blob"], str)


class TestTheRestStillWorks:
    def test_the_message_is_interpolated(self):
        from heldtospec.observability.json_formatter import HeldToSpecJsonFormatter

        record = logging.LogRecord(
            "n", logging.INFO, "/p/f.py", 10, "hello %s", ("world",), None
        )
        assert (
            json.loads(HeldToSpecJsonFormatter().format(record))["message"]
            == "hello world"
        )

    def test_an_exception_is_included(self):
        from heldtospec.observability.json_formatter import HeldToSpecJsonFormatter

        try:
            raise ValueError("boom")
        except ValueError:
            record = logging.LogRecord(
                "n", logging.ERROR, "/p/f.py", 1, "failed", (), sys.exc_info()
            )
        entry = json.loads(HeldToSpecJsonFormatter().format(record))
        assert "ValueError: boom" in entry["exception"]

    def test_the_output_is_one_line_of_valid_json(self):
        from heldtospec.observability.json_formatter import HeldToSpecJsonFormatter

        text = HeldToSpecJsonFormatter().format(_record())
        assert "\n" not in text
        json.loads(text)
