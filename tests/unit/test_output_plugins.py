import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import polars as pl
import pytest

from quivra.output.plugins import CsvOutput, JsonOutput, ParquetOutput, StdoutOutput
from quivra.output.registry import output_registry


# Mock ValidationResult
class MockValidationResult:
    def __init__(self, df):
        self.results = df


@pytest.fixture
def sample_result():
    df = pl.DataFrame(
        {
            "metric": ["row_count", "null_count"],
            "value": [100, 0],
            "column": [None, "id"],
        }
    )
    return MockValidationResult(df)


def test_registry_contains_defaults():
    available = output_registry.list_available()
    assert "json" in available
    assert "csv" in available
    assert "parquet" in available
    assert "stdout" in available


def test_json_output(sample_result, tmp_path):
    output_file = tmp_path / "results.json"
    plugin = JsonOutput()
    plugin.write(sample_result, {"path": str(output_file)})

    assert output_file.exists()
    content = json.loads(output_file.read_text())
    assert len(content) == 2
    assert content[0]["metric"] == "row_count"


def test_csv_output(sample_result, tmp_path):
    output_file = tmp_path / "results.csv"
    plugin = CsvOutput()
    plugin.write(sample_result, {"path": str(output_file)})

    assert output_file.exists()
    content = output_file.read_text()
    assert "row_count" in content
    assert "100" in content


def test_parquet_output(sample_result, tmp_path):
    output_file = tmp_path / "results.parquet"
    plugin = ParquetOutput()
    plugin.write(sample_result, {"path": str(output_file)})

    assert output_file.exists()
    df = pl.read_parquet(output_file)
    assert df.height == 2
    assert df["metric"][0] == "row_count"


def test_stdout_output(sample_result, capsys):
    plugin = StdoutOutput()
    plugin.write(sample_result, {})

    captured = capsys.readouterr()
    assert "row_count" in captured.out
    assert "null_count" in captured.out


class TestTheRichTableDoesNotParseUserData:
    """IC-52, open since early in the audit. `StdoutOutput` handed column
    names and cell values straight to Rich, which parses `[...]` in any string.

        a column named `a[/b]c`  -> MarkupError: closing tag '[/b]' at
                                    position 1 doesn't match any open tag
        a value `[bold red]X[/]` -> rendered as styled `X`, tags consumed

    The first crashed the run - reproduced end to end with a real CSV. The
    second is the quieter half: data that silently restyles the table it is
    displayed in, so what the user reads is not what the file contains.
    """

    def _result(self, column="col_a", value=1.0):
        import polars as pl

        class Result:
            passed = False
            violations = []
            results = pl.DataFrame(
                {
                    "task_name": ["t"],
                    "metric": ["m"],
                    "column": [column],
                    "value": [value],
                    "passed": [False],
                }
            )

        return Result()

    def _render(self, result, width=250):
        import io

        from rich.console import Console

        import quivra.output.plugins as plugins

        buffer = io.StringIO()
        original = plugins.console
        plugins.console = Console(file=buffer, width=width)
        try:
            plugins.StdoutOutput().write(result, {})
        finally:
            plugins.console = original
        return buffer.getvalue()

    def test_a_bracketed_column_name_does_not_raise(self):
        output = self._render(self._result(column="a[/b]c"))
        assert "a[/b]c" in output, output

    def test_a_value_containing_markup_is_shown_literally(self):
        output = self._render(self._result(value="[bold red]INJ[/bold red]"))
        assert "[bold red]INJ[/bold red]" in output, output

    def test_the_pass_fail_styling_still_works(self):
        """The case that must stay quiet - that markup is ours, and intended."""
        output = self._render(self._result())
        assert "FAIL" in output

    def test_an_ordinary_table_is_unchanged(self):
        output = self._render(self._result(column="customer_id"))
        assert "customer_id" in output
        assert "Validation Results" in output


class TestOutputPathsDoNotReachTheMarkupParser:
    """Same defect as `junit.py` (Finding 291), in four more places."""

    def _result(self):
        import polars as pl

        class Result:
            passed = True
            violations = []
            results = pl.DataFrame({"metric": ["m"], "value": [1.0]})

        return Result()

    def test_json_accepts_a_bracketed_path(self, tmp_path):
        from quivra.output.plugins import JsonOutput

        target = tmp_path / "a[/green]b.json"
        JsonOutput().write(self._result(), {"path": str(target)})
        assert target.exists()

    def test_csv_accepts_a_bracketed_path(self, tmp_path):
        from quivra.output.plugins import CsvOutput

        target = tmp_path / "a[/green]b.csv"
        CsvOutput().write(self._result(), {"path": str(target)})
        assert target.exists()

    def test_parquet_accepts_a_bracketed_path(self, tmp_path):
        from quivra.output.plugins import ParquetOutput

        target = tmp_path / "a[/green]b.parquet"
        ParquetOutput().write(self._result(), {"path": str(target)})
        assert target.exists()


class TestTheWebhookUrlIsNotPrinted:
    """A webhook URL is frequently *itself* the credential - a Slack endpoint
    is `https://hooks.slack.com/services/T.../B.../<token>` and anyone holding
    it can post to the channel. This printed the whole thing on the **success**
    path of every run, so it landed in CI logs::

        ✓ Results sent to webhook: https://hooks.slack.com/services/T0/B0/XXXXsecretTOKENxxxx

    and again on failure, and a third time in a logged traceback.
    """

    SECRET = "https://hooks.slack.com/services/T00000000/B00000000/XXXXsecretTOKENxxxx"
    TOKEN = "XXXXsecretTOKENxxxx"

    def _result(self):
        import polars as pl

        class Result:
            passed = True
            violations = []
            results = pl.DataFrame({"metric": ["m"], "value": [1.0]})

        return Result()

    def _write(self, request_impl, caplog=None):
        import io

        from rich.console import Console

        import quivra.output.plugins as plugins

        buffer = io.StringIO()
        original_console = plugins.console
        original_request = plugins.requests.request
        plugins.console = Console(file=buffer, width=300)
        plugins.requests.request = request_impl
        try:
            plugins.HttpOutput().write(self._result(), {"url": self.SECRET})
        finally:
            plugins.console = original_console
            plugins.requests.request = original_request
        return buffer.getvalue()

    def test_the_success_line_omits_the_token(self):
        class Response:
            def raise_for_status(self):
                return None

        output = self._write(lambda method, url, **kwargs: Response())
        assert self.TOKEN not in output, output
        assert "hooks.slack.com" in output, output

    def test_the_failure_line_omits_the_token(self):
        def boom(method, url, **kwargs):
            raise RuntimeError(f"connection failed for {url}")

        output = self._write(boom)
        assert self.TOKEN not in output, output

    def test_the_log_record_omits_the_token(self, caplog):
        import logging

        def boom(method, url, **kwargs):
            raise RuntimeError(f"connection failed for {url}")

        with caplog.at_level(logging.ERROR):
            self._write(boom)
        messages = " ".join(record.getMessage() for record in caplog.records)
        assert messages, "the failure was not logged"
        assert self.TOKEN not in messages, messages

    def test_the_webhook_handler_attaches_no_traceback(self):
        """`exc_info=True` re-printed the tokenised URL a third time. Scoped to
        the webhook handler - other handlers may legitimately want one."""
        import inspect

        from quivra.output.plugins import HttpOutput

        source = inspect.getsource(HttpOutput.write)
        # Comments stripped: the fix's own explanatory comment mentions
        # `exc_info=True`, and the first version of this test tripped on it.
        code = "\n".join(
            line for line in source.splitlines() if not line.lstrip().startswith("#")
        )
        assert "exc_info" not in code
        assert "_redact_url" in code


class TestUrlRedaction:
    import pytest as _pytest

    @_pytest.mark.parametrize(
        "url,expected",
        [
            (
                "https://hooks.slack.com/services/T0/B0/tok",
                "https://hooks.slack.com/...",
            ),
            ("https://example.com", "https://example.com"),
            ("http://user:pw@host/x?tok=1", "http://host/..."),
            ("not a url", "<redacted>"),
            ("", "<redacted>"),
        ],
    )
    def test_only_scheme_and_host_survive(self, url, expected):
        from quivra.output.plugins import _redact_url

        assert _redact_url(url) == expected

    def test_mask_credentials_alone_would_not_have_helped(self):
        """Why a local helper rather than `errors._mask_credentials`: the secret
        is a *path segment*, which that function does not match. See IC-79."""
        from quivra.errors import _mask_credentials

        url = "https://hooks.slack.com/services/T0/B0/XXXXsecretTOKENxxxx"
        assert _mask_credentials(url) == url
