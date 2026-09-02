"""A column name is user data, and it went into an HTML email body raw.

`EmailOutput` builds an HTML alternative part by f-string. A violation's
`scope` is the column the check ran against, and column names come from the
headers of the user's data file, so a CSV column called
`<script>alert(1)</script>` produced this in the body of an email::

    <strong>column_null_percentage (<script>alert(1)</script>)</strong><br>
    <strong>range_check (a & b)</strong><br>

Sixth untrusted-data-into-markup instance in this audit, after the Jupyter HTML
repr, both lineage renderers, and the Rich table in `output/plugins.py`
(IC-52). The bare `&` is the quieter half: it is invalid HTML on its own and
mail clients render it inconsistently.

The plain-text alternative part is deliberately **not** escaped - it is not
markup, and escaping it would show readers `&lt;script&gt;` in their terminal.

Separately: `_mask_credentials` was imported at the top of this module and
never called, while both of its network-plugin siblings (`slack.py`,
`teams.py`) import *and* call it. `write()` logs arbitrary exception text.
"""

import sys
from typing import Any

import pytest


class _Result:
    """Mimics `heldtospec.api.ValidationResult` as the plugin uses it."""

    def __init__(self, passed: bool = False, name: str = "col_a"):
        self.passed = passed
        self.results = [{"metric_name": "row_count", "value": 100}]
        self.violations = (
            []
            if passed
            else [
                # The keys `api.py` actually builds. This fixture originally
                # used `metric_name`/`scope`/`actual_value`/`threshold_value`,
                # copied from what email.py *read* rather than from what the
                # pipeline *produces* - so these tests passed while pinning a
                # shape no real run ever emits. See Finding 291.
                {
                    "metric": "column_null_percentage",
                    "column": name,
                    "value": 12.5,
                    "threshold_type": "max",
                    "threshold": 5.0,
                }
            ]
        )


HOSTILE = [
    "<script>alert(1)</script>",
    "a & b",
    '"quoted"',
    "<img src=x onerror=alert(1)>",
]


def _html(result: Any, config: dict[str, Any] | None = None) -> str:
    from heldtospec.output.email import EmailOutput

    return EmailOutput()._build_html_body(result, config or {})


class TestTheHtmlBodyEscapesUserData:
    @pytest.mark.parametrize("name", HOSTILE)
    def test_a_hostile_column_name_does_not_survive_as_markup(self, name):
        body = _html(_Result(name=name))
        assert name not in body, f"unescaped in the HTML email body: {body}"

    def test_a_script_tag_becomes_entities(self):
        body = _html(_Result(name="<script>alert(1)</script>"))
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in body
        assert "<script>" not in body

    def test_a_bare_ampersand_is_encoded(self):
        body = _html(_Result(name="a & b"))
        assert "a &amp; b" in body
        assert "(a & b)" not in body

    def test_the_comparison_symbol_is_encoded(self):
        """`min`/`max` render as `<`/`>`, which are markup characters too."""
        body = _html(_Result())
        assert "&gt;" in body
        assert "Actual: 12.5 > 5.0" not in body

    def test_an_ordinary_name_is_not_mangled(self):
        """The case that must stay quiet."""
        body = _html(_Result(name="customer_id"))
        assert "column_null_percentage (customer_id)" in body

    def test_a_passing_result_has_no_violations_section(self):
        body = _html(_Result(passed=True))
        assert "All checks passed" in body
        assert 'class="violations"' not in body


class TestThePlainTextPartIsNotEscaped:
    """It is not markup. Escaping it would show readers `&lt;script&gt;`."""

    def test_the_name_appears_verbatim(self):
        from heldtospec.output.email import EmailOutput

        text = EmailOutput()._build_text_body(_Result(name="a & b"), {})
        assert "(a & b)" in text
        assert "&amp;" not in text


class TestExceptionTextIsMasked:
    def test_a_send_failure_masks_credentials_in_the_log(self, caplog, monkeypatch):
        import logging

        from heldtospec.output import email as email_module

        def explode(*args, **kwargs):
            raise RuntimeError(
                "connect failed for smtp://user:hunter2@mail.example.com"
            )

        monkeypatch.setattr(email_module.EmailOutput, "_send_email", explode)
        config = {
            "smtp_host": "mail.example.com",
            "from_address": "a@example.com",
            "to_addresses": ["b@example.com"],
        }
        with caplog.at_level(logging.ERROR):
            email_module.EmailOutput().write(_Result(), config)

        messages = " ".join(record.getMessage() for record in caplog.records)
        assert messages, "the failure was not logged at all"
        assert "hunter2" not in messages, messages
        assert "mail.example.com" in messages, messages

    def test_the_masker_is_actually_called_by_this_module(self):
        """It was imported but unused before the F401 gate was enabled."""
        from pathlib import Path

        import heldtospec.output.email as email_module

        source = Path(email_module.__file__).read_text(encoding="utf-8")
        calls = source.count("_mask_credentials(")
        assert calls >= 3, f"imported but called only {calls} time(s)"

    def test_the_siblings_still_mask_too(self):
        """Pinning the convention this follows, so the three cannot drift.

        The convention has since MOVED, for a reason this test originally had
        no way to see: `_mask_credentials` is a no-op for a webhook URL,
        because the secret is a path segment (IC-79). slack.py and teams.py now
        use `_redact_url`. This asserted `_mask_credentials(` and so was simply
        right under the old contract - the second time that has happened in the
        audit. What matters is that each network plugin masks *with something
        that works for its own secret*, which is what it checks now.
        """
        from pathlib import Path

        import heldtospec.output.slack as slack_module
        import heldtospec.output.teams as teams_module

        for module in (slack_module, teams_module):
            source = Path(module.__file__).read_text(encoding="utf-8")
            assert "_redact_url" in source, module.__name__
            # And each still masks before logging a failure.
            assert "masked_url" in source, module.__name__

    def test_the_shared_redactor_actually_masks_a_webhook_url(self):
        """The property the convention rests on, which the old assertion did
        not check: that the function named is effective for this secret."""
        from heldtospec.errors import _mask_credentials, _redact_url

        url = "https://hooks.slack.com/services/T0/B0/XXXXsecretTOKEN"
        assert "XXXXsecretTOKEN" not in _redact_url(url)
        assert _mask_credentials(url) == url, "the old helper was a no-op here"


class TestAFailedSendDoesNotBreakTheRun:
    def test_write_swallows_and_logs(self, caplog, monkeypatch):
        """Deliberate: an unreachable mail server must not fail validation."""
        import logging

        from heldtospec.output import email as email_module

        monkeypatch.setattr(
            email_module.EmailOutput,
            "_send_email",
            lambda *a, **k: (_ for _ in ()).throw(OSError("no route to host")),
        )
        with caplog.at_level(logging.ERROR):
            email_module.EmailOutput().write(
                _Result(),
                {
                    "smtp_host": "h",
                    "from_address": "a@b.c",
                    "to_addresses": ["d@e.f"],
                },
            )
        assert "no route to host" in " ".join(r.getMessage() for r in caplog.records)

    def test_a_missing_required_option_is_reported_not_raised(self, caplog):
        import logging

        from heldtospec.output.email import EmailOutput

        with caplog.at_level(logging.ERROR):
            EmailOutput().write(_Result(), {})
        assert "smtp_host" in " ".join(r.getMessage() for r in caplog.records)


class TestTheTimestampIsAlreadyZoned:
    """Unlike the JSON log formatter (Finding 281), this one was already
    `datetime.now(timezone.utc)`. A property test, not a regression test."""

    def test_the_footer_says_utc(self):
        from heldtospec.output.email import EmailOutput

        text = EmailOutput()._build_text_body(_Result(), {})
        footer = [
            line for line in text.splitlines() if "Generated by HeldToSpec" in line
        ]
        assert footer and footer[0].endswith("UTC"), footer


def test_module_imports_cleanly_without_smtp_server():
    """smtplib is stdlib - no optional dependency to declare."""
    assert "smtplib" in sys.modules or __import__("smtplib")


class TestTheViolationKeysMatchWhatThePipelineProduces:
    """`api.py` builds violation dicts with these keys, and nothing else:

        {"metric", "column", "value", "threshold_type", "threshold", "message"}

    `message` joined them in finding 447; it is `None` for an ordinary
    threshold violation.

    EmailOutput read `metric_name`, `scope`, `actual_value` and
    `threshold_value` - four names that never exist - so every violation in
    every email rendered as::

        1. unknown
           Actual: N/A >

    while its sibling `junit.py`, reading the same dicts, rendered
    `Value 12.5 violated max threshold 5.0`. The sibling comparison is what
    found it.
    """

    def _real_violation(self) -> dict:
        return {
            "metric": "column_null_percentage",
            "column": "col_a",
            "value": 12.5,
            "threshold_type": "max",
            "threshold": 5.0,
            # `None` for an ordinary threshold violation; a pluggable
            # validator's explanation otherwise. See finding 447.
            "message": None,
        }

    def test_the_fixture_matches_the_keys_api_py_constructs(self):
        """Guard: pin the fixture to the producer, not to the consumer. This
        is the check whose absence let the whole class pass against a shape no
        real run emits."""
        import ast
        from pathlib import Path

        import heldtospec.api

        source = Path(heldtospec.api.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        built: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Dict) and node.keys:
                keys = {
                    k.value
                    for k in node.keys
                    if isinstance(k, ast.Constant) and isinstance(k.value, str)
                }
                if {"metric", "threshold_type"} <= keys:
                    built = keys
                    break
        assert built, "could not find the violation dict literal in api.py"
        assert built == set(self._real_violation()), (
            f"api.py builds {sorted(built)}, this fixture uses "
            f"{sorted(self._real_violation())}"
        )

    def test_the_text_body_names_the_metric_and_column(self):
        from heldtospec.output.email import EmailOutput

        result = _Result()
        result.violations = [self._real_violation()]
        text = EmailOutput()._build_text_body(result, {})
        assert "column_null_percentage (col_a)" in text
        assert "unknown" not in text
        assert "N/A" not in text

    def test_the_text_body_shows_the_actual_and_the_threshold(self):
        from heldtospec.output.email import EmailOutput

        result = _Result()
        result.violations = [self._real_violation()]
        assert "Actual: 12.5 > 5.0" in EmailOutput()._build_text_body(result, {})

    def test_the_html_body_shows_them_too_and_still_escapes(self):
        from heldtospec.output.email import EmailOutput

        result = _Result()
        violation = self._real_violation()
        violation["column"] = "<script>x</script>"
        result.violations = [violation]
        body = EmailOutput()._build_html_body(result, {})
        assert "column_null_percentage (&lt;script&gt;x&lt;/script&gt;)" in body
        assert "Actual: 12.5 &gt; 5.0" in body

    def test_junit_reads_the_same_dict_and_agrees(self):
        """The sibling, on the identical input."""
        import tempfile
        from pathlib import Path

        import polars as pl

        from heldtospec.output.junit import JunitOutput

        class Result:
            passed = False
            results = pl.DataFrame(
                {
                    "metric": ["column_null_percentage"],
                    "column": ["col_a"],
                    "value": [12.5],
                }
            )
            violations = [self._real_violation()]

        path = Path(tempfile.mkdtemp()) / "j.xml"
        JunitOutput().write(Result(), {"path": str(path)})
        assert "Value 12.5 violated max threshold 5.0" in path.read_text(
            encoding="utf-8"
        )
