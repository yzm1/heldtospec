"""ConfigValidationReport timestamps must be timezone-aware.

`datetime.utcnow()` is deprecated and *scheduled for removal*, and it returns a
naive datetime holding a UTC value. Serialized with `.isoformat()` into the
JUnit XML `timestamp` attribute that produced:

    timestamp="2026-08-14T12:41:32.398271"

with no offset, so any CI tool reading the file interprets a UTC instant as
local time.
"""

import io
import re
import warnings

from heldtospec.validation.formatters import JunitFormatter
from heldtospec.validation.models import ConfigValidationReport, ValidationSummary


def _summary():
    return ValidationSummary(
        status="passed",
        total_metrics=0,
        passed=0,
        failed=0,
        skipped=0,
        error=0,
        duration_seconds=0.0,
    )


def test_default_timestamp_is_timezone_aware():
    assert ConfigValidationReport().timestamp.tzinfo is not None


def test_default_timestamp_is_utc():
    ts = ConfigValidationReport().timestamp
    assert ts.utcoffset().total_seconds() == 0


def test_no_deprecation_warning_is_emitted():
    """utcnow() is scheduled for removal, so this is a future breakage."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        ConfigValidationReport()


def test_junit_xml_timestamp_carries_a_utc_marker():
    result = ConfigValidationReport(summary=_summary())
    stream = io.StringIO()
    JunitFormatter().write(result, stream)

    match = re.search(r'timestamp="([^"]+)"', stream.getvalue())
    assert match, "JUnit XML has no timestamp attribute"
    stamp = match.group(1)
    assert stamp.endswith("Z") or stamp.endswith("+00:00"), (
        f"JUnit timestamp {stamp!r} has no timezone marker; a UTC instant "
        f"will be read as local time"
    )


def test_converter_timestamps_are_aware():
    """The other two construction sites must agree with the default."""
    import polars as pl

    from heldtospec.config import RootConfig
    from heldtospec.errors import ExitCode
    from heldtospec.validation.converter import convert_to_report

    empty = convert_to_report(pl.DataFrame(), [], ExitCode.SUCCESS, RootConfig())
    assert empty.timestamp.tzinfo is not None
