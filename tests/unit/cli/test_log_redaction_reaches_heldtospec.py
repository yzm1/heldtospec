"""`--redact-secrets` must redact heldtospec's own log messages.

`configure_logging` attached `RedactingFilter` to the handler `basicConfig`
installs on the **root** logger. The heldtospec logger has its own handler and
`propagate=False`, so its records never reached that handler and never met the
filter. The security feature silently did nothing for the logs most likely to
carry credentials::

    ERROR    [heldtospec] connecting with password=hunter2 token=abc123

These run as subprocesses against real stderr on purpose. An in-process
`redirect_stderr` reported "SECRET LEAKED: False" for the leaking build,
because the handler holds a reference to the original stream - the capture,
not the code, was wrong.
"""

import subprocess
import sys
import textwrap

SECRET = "hunter2"
TOKEN = "abc123"


def _run(redact: bool, message: str) -> str:
    script = textwrap.dedent(f"""
        import logging
        from heldtospec.cli.log import configure_logging
        from heldtospec.log import LOGGER_NAME
        configure_logging(verbosity=0, redact_secrets={redact})
        logging.getLogger(LOGGER_NAME).error({message!r})
    """)
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, timeout=180
    )
    return result.stdout + result.stderr


class TestHeldToSpecLogsAreRedacted:
    def test_a_password_does_not_reach_the_terminal(self):
        out = _run(True, f"connecting with password={SECRET}")
        assert SECRET not in out, "password printed in clear despite --redact-secrets"
        assert "REDACTED" in out

    def test_a_token_does_not_reach_the_terminal(self):
        out = _run(True, f"auth token={TOKEN} used")
        assert TOKEN not in out
        assert "REDACTED" in out

    def test_several_secrets_in_one_line(self):
        out = _run(True, f"password={SECRET} token={TOKEN}")
        assert SECRET not in out and TOKEN not in out

    def test_a_child_logger_is_also_redacted(self):
        """Modules log through `heldtospec.<module>`, which propagates to heldtospec."""
        script = textwrap.dedent(f"""
            import logging
            from heldtospec.cli.log import configure_logging
            from heldtospec.log import LOGGER_NAME
            configure_logging(verbosity=0, redact_secrets=True)
            logging.getLogger(LOGGER_NAME + ".evaluator").error(
                "connecting with password={SECRET}"
            )
        """)
        result = subprocess.run(
            [sys.executable, "-c", script], capture_output=True, text=True, timeout=180
        )
        combined = result.stdout + result.stderr
        assert SECRET not in combined, "child logger bypassed redaction"


class TestRedactionIsOptIn:
    def test_without_the_flag_the_message_is_untouched(self):
        """The risk of the fix is redacting when nobody asked."""
        out = _run(False, f"connecting with password={SECRET}")
        assert SECRET in out

    def test_ordinary_messages_are_not_mangled(self):
        out = _run(True, "loaded 3 rows from sales.csv")
        assert "loaded 3 rows from sales.csv" in out


class TestLogMarkup:
    def test_bracketed_text_does_not_break_third_party_logging(self):
        """The root RichHandler had markup=True.

        heldtospec's own records never reach it (own handler, propagate=False), so
        this only ever affected libraries logging through the root - narrow,
        but free to fix since nothing in heldtospec's logging uses markup.
        """
        script = textwrap.dedent("""
            import logging
            from heldtospec.cli.log import configure_logging
            configure_logging(verbosity=1)
            logging.getLogger("some_third_party").warning("path /tmp/x[0]/f a[/b]c")
        """)
        result = subprocess.run(
            [sys.executable, "-c", script], capture_output=True, text=True, timeout=180
        )
        combined = result.stdout + result.stderr
        assert "MarkupError" not in combined
        assert "Logging error" not in combined
        assert "a[/b]c" in combined, "the message was swallowed as markup"
