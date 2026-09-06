"""The pre-flight that decides a remote source is not worth reading.

`check_remote_source` runs before any bytes are parsed and can refuse the
source outright, so its boundaries are the difference between a run that
works and a run that reports a problem the data does not have. It measured
with sixteen surviving mutants across every clause that makes that decision:
the byte-limit parser, the size comparison, the HTML detection, the stall
deadline, and the early return that decides whether to make the metadata call
at all.

Three of those matter more than their size suggests.

**`HELDTOSPEC_MAX_REMOTE_BYTES=0` must mean "no limit", not "limit of zero".**
The parser rejects non-positive values and warns. Tightened to `< 0`, zero
becomes a real ceiling, and every remote source in the world is over it --
turning a knob a user set to disable the check into one that refuses
everything.

**The size comparison is strict.** A file of exactly the configured limit is
within it. A boundary that refuses the value it names is the kind users
discover by having a working pipeline stop.

**The early return is a conjunction, and both halves are load-bearing.** The
metadata call is skipped only for non-HTTP protocols *and* only when no
ceiling is configured, because the comment above it records what the call
costs where credentials are absent: abfs 85.10s, gs 24.24s. Relax it one way
and HTTP sources stop being checked for HTML; relax it the other and object
storage pays that cost again.

The `_human` cases are here because the numbers appear in the error message a
user reads to decide whether to raise the limit, and every one of its four
clauses was free.
"""

from __future__ import annotations

import pytest

from heldtospec.errors import RemoteSourceError
from heldtospec.ingest import remote_guard
from heldtospec.ingest.remote_guard import (
    _ALLOW_HTML_ENV,
    _DEFAULT_TIMEOUT_SECONDS,
    _MAX_BYTES_ENV,
    _TIMEOUT_ENV,
    _configured_max_bytes,
    _configured_timeout,
    _human,
    check_remote_source,
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in (_MAX_BYTES_ENV, _ALLOW_HTML_ENV, "HELDTOSPEC_REMOTE_TIMEOUT"):
        monkeypatch.delenv(name, raising=False)


class TestReadingTheByteCeiling:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("1024", 1024),
            ("0", None),
            ("-1", None),
            ("not a number", None),
            ("", None),
        ],
    )
    def test_what_each_setting_means(self, monkeypatch, raw, expected):
        """`0` is the case that carries the defect: read as a ceiling rather
        than as "unset", it refuses every source there is."""
        monkeypatch.setenv(_MAX_BYTES_ENV, raw)

        assert _configured_max_bytes() == expected

    def test_an_unset_variable_is_no_limit(self):
        assert _configured_max_bytes() is None

    def test_a_rejected_setting_says_so(self, monkeypatch, caplog):
        """Silently ignoring it would leave a user believing a ceiling
        applies when none does -- which is the failure the ceiling exists to
        prevent, arrived at from the other side."""
        monkeypatch.setenv(_MAX_BYTES_ENV, "0")

        with caplog.at_level("WARNING"):
            _configured_max_bytes()

        assert _MAX_BYTES_ENV in caplog.text


class TestReadingTheDeadline:
    """The same two shapes as the byte ceiling, on the other knob.

    They are worth stating separately because the consequence differs. A
    mis-read ceiling refuses good sources; a mis-read deadline restores the
    unbounded hang this module was written to end -- `object_store` ignores
    timeout options, so nothing downstream can impose one.
    """

    def test_a_configured_deadline_is_used(self, monkeypatch):
        """Inverting the emptiness check makes every configured value fall
        back to the default, so the knob silently stops working."""
        monkeypatch.setenv(_TIMEOUT_ENV, "5")

        assert _configured_timeout() == 5.0

    def test_an_unset_deadline_is_the_default(self):
        assert _configured_timeout() == _DEFAULT_TIMEOUT_SECONDS

    @pytest.mark.parametrize("raw", ["0", "-1", "not a number", "   "])
    def test_a_deadline_that_is_not_a_positive_number_is_the_default(
        self, monkeypatch, raw
    ):
        """Zero is the one that matters: it reads as "no deadline", which is
        the state this exists to end rather than a way to opt out of it."""
        monkeypatch.setenv(_TIMEOUT_ENV, raw)

        assert _configured_timeout() == _DEFAULT_TIMEOUT_SECONDS

    def test_a_rejected_deadline_says_so(self, monkeypatch, caplog):
        monkeypatch.setenv(_TIMEOUT_ENV, "0")

        with caplog.at_level("WARNING"):
            _configured_timeout()

        assert _TIMEOUT_ENV in caplog.text


class TestTheSizesInTheMessage:
    @pytest.mark.parametrize(
        ("size", "rendered"),
        [
            (0, "0 B"),
            (512, "512 B"),
            (1023, "1023 B"),
            (1024, "1.0 KiB"),
            (1536, "1.5 KiB"),
            (1024**2, "1.0 MiB"),
            (1024**3, "1.0 GiB"),
            (1024**4, "1.0 TiB"),
            (5 * 1024**4, "5.0 TiB"),
        ],
    )
    def test_how_a_size_is_written(self, size, rendered):
        """1023 against 1024 pins the strict comparison; 512 against 1536
        pins bytes rendering whole and larger units to one decimal; 5 TiB
        pins the escape that stops the loop running out of units."""
        assert _human(size) == rendered


class _FakeFilesystem:
    def __init__(self, info):
        self._info = info

    def info(self, _resolved):
        return self._info


def _serve(monkeypatch, info=None, raises=None, elapsed=0.0):
    """Answer the pre-flight's metadata call without a network."""
    import fsspec

    calls: list[str] = []

    def url_to_fs(path, **_options):
        calls.append(path)
        if raises is not None:
            raise raises
        return _FakeFilesystem(info), path

    monkeypatch.setattr(fsspec.core, "url_to_fs", url_to_fs)

    # The clock starts at a large arbitrary origin, not at zero.
    #
    # `elapsed = monotonic() - started` reads identically to `+` when the
    # origin is 0.0, so a fixture starting there leaves the subtraction
    # unheld, and a mutant adding the two would call every fast failure a
    # stall. `monotonic()` counts from an unspecified origin anyway, so zero
    # is the one value it realistically never has.
    origin = 1_000_000.0
    clock = iter([origin, origin + elapsed])
    monkeypatch.setattr(
        remote_guard.time, "monotonic", lambda: next(clock, origin + elapsed)
    )
    return calls


class TestRefusingAPageWhereDataWasExpected:
    HTML = {"mimetype": "text/html; charset=utf-8", "size": 10}

    def test_html_answering_for_a_csv_is_refused(self, monkeypatch):
        _serve(monkeypatch, info=self.HTML)

        with pytest.raises(RemoteSourceError) as raised:
            check_remote_source("https://example.test/data.csv", ".csv")

        assert "text/html" in str(raised.value)
        assert _ALLOW_HTML_ENV in str(raised.value)

    def test_unless_the_source_really_is_html(self, monkeypatch):
        _serve(monkeypatch, info=self.HTML)
        monkeypatch.setenv(_ALLOW_HTML_ENV, "1")

        assert check_remote_source("https://example.test/data.csv", ".csv") is None

    def test_a_non_html_content_type_is_not_refused(self, monkeypatch):
        """Non-vacuity: the refusal is about the content type, not about
        every response."""
        _serve(monkeypatch, info={"mimetype": "text/csv", "size": 10})

        assert check_remote_source("https://example.test/data.csv", ".csv") is None

    def test_an_extension_that_is_allowed_to_be_html_is_not_refused(self, monkeypatch):
        """The guarded-extension clause. `.html` arriving as HTML is the
        source working correctly."""
        _serve(monkeypatch, info=self.HTML)

        assert check_remote_source("https://example.test/page.html", ".html") is None

    def test_a_response_with_no_content_type_is_not_refused(self, monkeypatch):
        _serve(monkeypatch, info={"size": 10})

        assert check_remote_source("https://example.test/data.csv", ".csv") is None


class TestTheSizeCeiling:
    def test_a_file_of_exactly_the_limit_is_allowed(self, monkeypatch):
        """Strictly over. A boundary that refuses the value it names is how
        a working pipeline stops for no reason a user can see."""
        monkeypatch.setenv(_MAX_BYTES_ENV, "1024")
        _serve(monkeypatch, info={"size": 1024})

        assert check_remote_source("https://example.test/d.csv", ".csv") is None

    def test_one_byte_over_is_refused(self, monkeypatch):
        monkeypatch.setenv(_MAX_BYTES_ENV, "1024")
        _serve(monkeypatch, info={"size": 1025})

        with pytest.raises(RemoteSourceError) as raised:
            check_remote_source("https://example.test/d.csv", ".csv")

        assert "1.0 KiB" in str(raised.value)
        assert _MAX_BYTES_ENV in str(raised.value)

    def test_no_ceiling_allows_any_size(self, monkeypatch):
        _serve(monkeypatch, info={"size": 10**12})

        assert check_remote_source("https://example.test/d.csv", ".csv") is None

    def test_a_size_the_server_did_not_report_is_not_compared(self, monkeypatch):
        monkeypatch.setenv(_MAX_BYTES_ENV, "1024")
        _serve(monkeypatch, info={"size": None})

        assert check_remote_source("https://example.test/d.csv", ".csv") is None


class TestWhetherTheMetadataCallHappensAtAll:
    def test_object_storage_with_no_ceiling_is_not_asked(self, monkeypatch):
        """Both halves of the guard. The comment above it records the cost
        this avoids: abfs 85.10s and gs 24.24s spent walking a credential
        chain before failing, paid by a call whose answer nothing reads."""
        calls = _serve(monkeypatch, info={"mimetype": "text/html", "size": 1})

        assert check_remote_source("s3://bucket/d.csv", ".csv") is None
        assert calls == []

    def test_object_storage_with_a_ceiling_is_asked(self, monkeypatch):
        """The second half: a configured ceiling is a reason to ask, even
        where the HTML question is meaningless."""
        monkeypatch.setenv(_MAX_BYTES_ENV, "10")
        calls = _serve(monkeypatch, info={"size": 11})

        with pytest.raises(RemoteSourceError):
            check_remote_source("s3://bucket/d.csv", ".csv")

        assert calls == ["s3://bucket/d.csv"]

    def test_http_with_no_ceiling_is_still_asked(self, monkeypatch):
        """The first half: HTTP is always asked, because the HTML question
        only arises there. Relaxing this stops every web source being
        checked for a login page."""
        calls = _serve(monkeypatch, info={"mimetype": "text/html", "size": 1})

        with pytest.raises(RemoteSourceError):
            check_remote_source("https://example.test/d.csv", ".csv")

        assert calls == ["https://example.test/d.csv"]


class TestTellingAStallFromAFailure:
    def test_a_server_that_used_the_whole_deadline_is_a_stall(self, monkeypatch):
        """Exactly the deadline counts. The read that would follow cannot be
        given one -- Polars reads through object_store, which ignores timeout
        options -- so falling through here means hanging instead of failing."""
        monkeypatch.setenv("HELDTOSPEC_REMOTE_TIMEOUT", "30")
        _serve(monkeypatch, raises=FileNotFoundError("gone"), elapsed=30.0)

        with pytest.raises(RemoteSourceError) as raised:
            check_remote_source("https://example.test/d.csv", ".csv")

        assert "did not respond within 30s" in str(raised.value)

    def test_a_server_that_refused_immediately_is_not(self, monkeypatch):
        """`fsspec` reports a timeout, a refused connection and a genuine 404
        as the same `FileNotFoundError`. Only the clock separates them, and a
        refusal returns at once -- so this must fall through and let the real
        read produce the actionable error."""
        monkeypatch.setenv("HELDTOSPEC_REMOTE_TIMEOUT", "30")
        _serve(monkeypatch, raises=FileNotFoundError("gone"), elapsed=0.01)

        assert check_remote_source("https://example.test/d.csv", ".csv") is None

    def test_a_slow_protocol_with_no_deadline_is_not_a_stall(self, monkeypatch):
        """The `options` half. Azure's credential chain takes over 30 seconds
        to exhaust itself before reporting an ordinary auth failure; reading
        that as a stall replaces a clear 403 with a wrong diagnosis."""
        monkeypatch.setenv(_MAX_BYTES_ENV, "1024")
        _serve(monkeypatch, raises=PermissionError("403"), elapsed=999.0)

        assert check_remote_source("abfs://c/d.csv", ".csv") is None
