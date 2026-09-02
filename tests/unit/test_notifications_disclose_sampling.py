"""Slack, Teams and email announce the verdict to people who see nothing else.

Findings 453 and 454 made the JSON envelope, the terminal summary, the history
database and the junit report all state when a run examined only part of the
data. The notification surfaces did not, and they are the ones whose whole
purpose is to carry the verdict to someone who will not open any of the others:
a "✅ All checks passed" in a channel, for a gate that read 1% of the rows.

The notice is shared (`output.processing.sampling_notice`) rather than written
four times. Finding 447 was four renderers each dropping the same field, and
four copies of a sentence drift apart the same way.

It is emitted regardless of `include_summary`, because it is a caveat on the
verdict rather than a detail of it - switching off the metrics summary should
not switch off the statement that the metrics covered a subset.
"""

import polars as pl
import pytest

from heldtospec.api import ValidationResult
from heldtospec.errors import ExitCode
from heldtospec.output.processing import sampling_notice
from heldtospec.output.registry import output_registry

CLAIM = "did not read the whole dataset"
SAMPLING = {
    "run": {"strategy": "head", "size": 100, "seed": 42, "stratify_col": None},
    "sources": {},
}


def _result(sampling):
    return ValidationResult.from_pipeline(
        results=pl.DataFrame(
            {
                "metric": ["column_max"],
                "column": ["v"],
                "value": [1.0],
                "passed": [True],
            }
        ),
        violations=[],
        exit_code=ExitCode.SUCCESS,
        metadata={"sampling": sampling} if sampling else {},
    )


def _rendered(target_name, result, config=None):
    target = output_registry.get(target_name)()
    if target_name == "email":
        return "\n".join(
            getattr(target, name)(result, config or {})
            for name in ("_build_text_body", "_build_html_body")
        )
    builder = getattr(target, "_build_message", None) or getattr(
        target, "_build_card", None
    )
    assert builder is not None, f"{target_name} exposes no message builder"
    return str(builder(result, config or {}))


@pytest.mark.parametrize("target_name", ["slack", "teams", "email"])
def test_a_sampled_run_is_disclosed(target_name):
    assert CLAIM in _rendered(target_name, _result(SAMPLING))


@pytest.mark.parametrize("target_name", ["slack", "teams", "email"])
def test_a_full_run_makes_no_such_claim(target_name):
    """A caveat that always appears is not a caveat."""
    assert CLAIM not in _rendered(target_name, _result(None))


@pytest.mark.parametrize("target_name", ["slack", "teams", "email"])
def test_turning_off_the_summary_does_not_hide_it(target_name):
    """`include_summary: false` trims detail. The coverage of the checks is not
    detail - it qualifies the verdict itself."""
    rendered = _rendered(target_name, _result(SAMPLING), {"include_summary": False})
    assert CLAIM in rendered


def test_the_notice_names_sources_when_there_is_no_run_flag():
    """Per-file `sampling:` subsets a source with no command-line flag, so the
    run-level branch is empty and the sources have to carry the message."""
    notice = sampling_notice(
        _result({"run": None, "sources": {"s.a": {"strategy": "head", "size": 100}}})
    )
    assert notice and "s.a" in notice


def test_the_notice_is_absent_for_a_full_run():
    assert sampling_notice(_result(None)) is None
