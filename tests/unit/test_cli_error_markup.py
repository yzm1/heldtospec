"""The error reporter must not be broken by the errors it reports.

`print_error` built a Rich markup string from `error.message` - usually
`str(exception)`, which quotes config keys, column names and file paths - so
ordinary input killed the reporter itself::

    print_error(ConfigError("column a[/b]c is missing"))
    -> MarkupError: closing tag '[/b]' at position 8 doesn't match any open tag

A traceback about markup in place of the error the user needed to read. Others
were merely misrendered: `[red]bad[/red] value` printed as `bad value`.

`print_error` has five call sites in `main.py`. `format_threshold_violation`
and `print_threshold_violations` have none in `src/` and are not exported from
`heldtospec.cli.__all__`, so those two are dead-code hygiene rather than a live
defect - fixed together because it is one mistake in one file.
"""

import io
from dataclasses import dataclass

import pytest
from rich.console import Console

import heldtospec.cli.errors as errors_mod
from heldtospec.cli.errors import (
    HeldToSpecUserError,
    format_config_error,
    format_metric_error,
    print_error,
)
from heldtospec.errors import ConfigError

HOSTILE = [
    "a[/b]c",
    "[red]evil[/red]",
    "[/close_without_open]",
    "[bogus tag]",
    "unclosed [bold here",
    "col[0]",
]


@pytest.fixture
def captured(monkeypatch):
    """Swap the module console for one writing to a buffer."""
    buf = io.StringIO()
    monkeypatch.setattr(
        errors_mod, "console", Console(file=buf, width=200, no_color=True)
    )
    return buf


def _flat(buf) -> str:
    """Panel borders wrap; collapse whitespace so content is searchable."""
    return " ".join(buf.getvalue().split())


class TestPrintErrorSurvivesItsInput:
    @pytest.mark.parametrize("payload", HOSTILE)
    def test_a_message_with_brackets_does_not_raise(self, captured, payload):
        print_error(ConfigError(f"column {payload} is missing"))
        assert "missing" in _flat(captured)

    @pytest.mark.parametrize("payload", HOSTILE)
    def test_a_location_with_brackets_does_not_raise(self, captured, payload):
        print_error(format_config_error("boom", config_path=f"/tmp/{payload}/c.yaml"))
        assert "boom" in _flat(captured)

    def test_a_suggestion_with_brackets_does_not_raise(self, captured):
        print_error(HeldToSpecUserError(title="T", message="m", suggestion="a[/b]c"))
        assert "m" in _flat(captured)

    def test_available_options_with_brackets_do_not_raise(self, captured):
        print_error(
            HeldToSpecUserError(
                title="T", message="m", available_options=["a[/b]c", "ok"]
            )
        )
        assert "ok" in _flat(captured)

    def test_a_title_with_brackets_does_not_raise(self, captured):
        print_error(HeldToSpecUserError(title="a[/b]c", message="m"))
        assert "m" in _flat(captured)

    @pytest.mark.parametrize("payload", HOSTILE)
    def test_the_text_is_shown_literally(self, captured, payload):
        """Not merely "does not crash" - the user must see what was written."""
        print_error(ConfigError(f"column {payload} is missing"))
        assert payload in _flat(captured), f"{payload!r} was swallowed as markup"

    def test_a_plain_message_still_reads_normally(self, captured):
        """Escaping must not mangle ordinary errors."""
        print_error(ConfigError("dataset 'sales' not found"))
        out = _flat(captured)
        assert "dataset 'sales' not found" in out
        # Passing an exception straight in titles the panel with the exception
        # class; "Configuration Error" is what format_config_error produces.
        assert "ConfigError" in out

    def test_a_formatted_config_error_keeps_its_title(self, captured):
        print_error(format_config_error("bad key", config_path="c.yaml"))
        out = _flat(captured)
        assert "Configuration Error" in out
        assert "bad key" in out
        assert "c.yaml" in out

    def test_string_and_exception_inputs_both_work(self, captured):
        print_error("plain string a[/b]c")
        print_error(ValueError("exception a[/b]c"))
        out = _flat(captured)
        assert "plain string a[/b]c" in out
        assert "exception a[/b]c" in out


@dataclass
class _Violation:
    metric: str
    column: str | None
    value: object
    threshold: object
    threshold_type: str


class TestThresholdFormatting:
    """Dead code in src/, but the same mistake - fixed with the rest."""

    @pytest.mark.parametrize("payload", HOSTILE)
    def test_violations_table_renders_hostile_column_names(self, captured, payload):
        from heldtospec.cli.errors import print_threshold_violations

        print_threshold_violations([_Violation("row_count", payload, 5, 10, "min")])
        assert payload in captured.getvalue()

    @pytest.mark.parametrize("payload", HOSTILE)
    def test_single_violation_renders_literally(self, captured, payload):
        from heldtospec.cli.errors import format_threshold_violation

        line = format_threshold_violation(_Violation("m", payload, 1, 2, "min"))
        errors_mod.console.print(line)
        assert payload in captured.getvalue()

    def test_an_ordinary_violation_still_reads_normally(self, captured):
        from heldtospec.cli.errors import print_threshold_violations

        print_threshold_violations(
            [_Violation("row_count", "customer_id", 5, 10, "min")]
        )
        out = _flat(captured)
        assert "row_count" in out and "customer_id" in out


def test_metric_error_suggestion_is_unaffected():
    """suggest_similar is pure string work; guard it stayed that way."""
    err = format_metric_error("row_cont", "unknown", ["row_count", "column_max"])
    assert "row_count" in err.suggestion
    assert "[" not in err.suggestion  # no markup crept in
