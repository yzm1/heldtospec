"""Redaction has two jobs, and the suite only tested one of them.

`_redact_url` and `redact_url_in_message` strip credentials, tokens and paths
out of URLs before they reach a log line or an error message. The existing
tests assert the half that is obviously security: `SECRET not in masked`.

That assertion is satisfied by every possible over-redaction. It passes for
`<redacted>`, for the empty string, for a function that returns a constant. So
the whole of the *other* half -- that enough survives for the message to still
name what failed -- was unheld, and mutation found it: turning
`not scheme or not netloc` into `scheme or not netloc` replaces every valid URL
with `<redacted>`, and every existing test still passes.

An operator who is told "reading <redacted> failed" has been protected from a
leak and given nothing to act on. That is not a safe failure, it is a silent
one, and it is the failure mode the one-sided assertion cannot see. So every
case here asserts both directions: what must be gone, and what must remain.

The redaction is deliberately fail-closed: anything without a scheme *and* a
network location becomes `<redacted>` entirely, which is why `file:///etc/passwd`
and a bare string are given no benefit of the doubt. That asymmetry is
asserted too, because it is the one place where destroying the message is the
right answer.
"""

from __future__ import annotations

import pytest

from heldtospec.errors import _redact_url, redact_url_in_message

SECRET = "s3cr3t-token-value"


class TestWhatIsRemoved:
    """The half that was already covered, kept so the pair is readable."""

    @pytest.mark.parametrize(
        "url",
        [
            f"https://user:{SECRET}@example.com/path",
            f"https://example.com/path?token={SECRET}",
            f"s3://key:{SECRET}@bucket/object.parquet",
            f"https://example.com/{SECRET}/data.csv",
        ],
    )
    def test_the_secret_does_not_survive(self, url: str):
        assert SECRET not in _redact_url(url)

    def test_a_password_in_the_userinfo_is_gone_with_the_user(self):
        assert "user" not in _redact_url(f"https://user:{SECRET}@example.com/p")

    def test_the_query_string_is_gone_entirely(self):
        assert "token" not in _redact_url("https://example.com/p?token=abc")


class TestWhatMustRemain:
    """The half nothing asserted, and the reason the message exists at all."""

    def test_the_scheme_and_host_survive(self):
        assert _redact_url(f"https://user:{SECRET}@example.com/path") == (
            "https://example.com/..."
        )

    def test_a_different_host_is_still_distinguishable(self):
        """The property, rather than one string: two failures against
        different hosts must not redact to the same text."""
        first = _redact_url("https://alpha.example/data?k=1")
        second = _redact_url("https://beta.example/data?k=1")

        assert first != second

    def test_the_scheme_is_kept_because_it_names_the_backend(self):
        """`s3://` failing and `https://` failing are different problems."""
        assert _redact_url(f"s3://key:{SECRET}@bucket/obj.parquet") == (
            "s3://bucket/..."
        )

    def test_that_there_was_a_path_is_recorded_without_the_path(self):
        assert _redact_url("https://example.com/a/b/c") == "https://example.com/..."

    def test_a_query_alone_still_marks_that_something_was_dropped(self):
        """`/...` is the only signal that anything followed the host. A URL
        with a query and no path must still carry it, or a reader cannot tell
        a bare endpoint from one with parameters."""
        assert _redact_url("https://example.com/?q=1") == "https://example.com/..."

    def test_a_bare_host_carries_no_such_mark(self):
        """Non-vacuity for the row above: the marker has to mean something."""
        assert _redact_url("https://example.com") == "https://example.com"
        assert _redact_url("https://example.com/") == "https://example.com"


class TestWhenRedactingEverythingIsCorrect:
    """Fail-closed: no scheme *and* host means no benefit of the doubt."""

    @pytest.mark.parametrize(
        "url",
        ["not a url", "", "://broken", "file:///etc/passwd", "mailto:a@b.example"],
    )
    def test_it_is_replaced_wholesale(self, url: str):
        assert _redact_url(url) == "<redacted>"

    def test_a_local_path_is_not_treated_as_a_host(self):
        """`file:///etc/passwd` has a scheme and no network location. Keeping
        the scheme and dropping the rest would print `file:///...`, which
        looks like a redaction that worked and tells the reader nothing --
        while a URL that genuinely has a host keeps one."""
        assert _redact_url("file:///etc/passwd") == "<redacted>"
        assert _redact_url("https://example.com/x") != "<redacted>"


class TestRedactingInsideAMessage:
    """`redact_url_in_message` substitutes the redaction into prose."""

    def test_the_credential_bearing_url_is_replaced(self):
        message = f"failed to read https://u:{SECRET}@h.example/data.csv: 404"

        redacted = redact_url_in_message(
            message, f"https://u:{SECRET}@h.example/data.csv"
        )

        assert SECRET not in redacted
        assert "h.example" in redacted
        assert "404" in redacted, "the part that says what went wrong survives"

    def test_an_empty_url_leaves_the_message_alone(self):
        """`"abc".replace("", x)` inserts `x` between every character, so an
        absent URL would shred the message it is meant to protect."""
        assert redact_url_in_message("no url here", "") == "no url here"

    def test_a_present_url_does_not_leave_the_message_alone(self):
        """The inverse of the row above, and the one that matters: reversing
        that guard returns the message with its credentials intact."""
        message = f"reading https://u:{SECRET}@h.example/d.csv failed"

        assert redact_url_in_message(
            message, f"https://u:{SECRET}@h.example/d.csv"
        ) != (message)
        assert SECRET not in redact_url_in_message(
            message, f"https://u:{SECRET}@h.example/d.csv"
        )

    def test_a_root_path_does_not_turn_every_slash_into_an_ellipsis(self):
        """The path is replaced separately, and a path of exactly `/` is one
        character. Replacing it would rewrite every slash in the sentence."""
        message = "reading https://h.example/ failed after 3/5 retries"

        redacted = redact_url_in_message(message, "https://h.example/")

        assert "3/5" in redacted, "an unrelated slash was rewritten"

    def test_a_real_path_is_replaced(self):
        """Non-vacuity: the path substitution has to do something."""
        message = "reading https://h.example/private/data.csv failed"

        redacted = redact_url_in_message(message, "https://h.example/private/data.csv")

        assert "private" not in redacted
        assert "h.example" in redacted


class TestTheOneSidedAssertionOnItsOwn:
    """Why the tests above are written in pairs.

    Kept as an executable note: the assertion the suite already had is true of
    an implementation that destroys everything, so it cannot be the only one.
    """

    def test_absence_of_the_secret_is_satisfied_by_total_redaction(self):
        destroyed = "<redacted>"

        assert SECRET not in destroyed, (
            "the pre-existing assertion holds for output that keeps nothing, "
            "which is why every case here also asserts what survives"
        )
