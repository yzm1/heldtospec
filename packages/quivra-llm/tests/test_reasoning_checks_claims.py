"""A metric named `_llm` must not be a text-length heuristic in disguise.

`reasoning_quality_assessment_llm` logged "is experimental and requires LLM
client setup" and scored with::

    score = min(5, max(1, len(reasoning) // 50))

No provider, no connection, no API key - the warning asked users to configure
something the metric never consults. Core had the identical defect in
`ResearchSourceHallucinationProxy` and fixed it by stating what the code does
while keeping the registered name, so existing configs keep loading.

These tests pin the claim against the implementation, so the two cannot drift
apart again: if a real LLM call is ever added, the "no LLM" assertions fail and
force the docstring to be updated with it.
"""

import pathlib

import polars as pl
import pytest

from quivra_llm import reasoning_checks
from quivra_llm.reasoning_checks import ReasoningQualityAssessmentLLM

SOURCE = pathlib.Path(reasoning_checks.__file__).read_text(encoding="utf-8")


def test_the_module_really_makes_no_llm_call():
    """The docstring's central claim, checked against the source rather than
    trusted. Re-derived, so adding a provider import fails here."""
    for forbidden in ("openai", "LLMProvider", "requests", "httpx", "urllib"):
        assert forbidden not in SOURCE, (
            f"{forbidden!r} appears in reasoning_checks.py - the 'No LLM is "
            "involved' claim in the docstring is now false"
        )


def test_the_docstring_states_that_no_llm_is_involved():
    """The name ends in `_llm`; the docstring has to correct it."""
    assert "No LLM is involved" in (ReasoningQualityAssessmentLLM.__doc__ or "")


def test_no_misleading_setup_warning_is_emitted(caplog):
    """It used to tell users to set up an LLM client it never consults."""
    with caplog.at_level("WARNING"):
        ReasoningQualityAssessmentLLM()(pl.LazyFrame({"r": ["some reasoning text"]}))
    assert "LLM client setup" not in caplog.text


def test_the_registered_name_is_unchanged():
    """Kept deliberately: renaming would break existing configs silently."""
    assert ReasoningQualityAssessmentLLM.name == "reasoning_quality_assessment_llm"


class TestTheScaleIsOneToFive:
    """The value is 1-5, so a `min:` rule written as a fraction is vacuous."""

    def test_the_floor_is_one_not_zero(self):
        result = ReasoningQualityAssessmentLLM()(pl.LazyFrame({"r": ["x"]}))
        assert result.value == pytest.approx(1.0)

    def test_a_fractional_gate_can_never_fail(self):
        """`min: 0.8` looks like a sensible quality floor and is meaningless."""
        result = ReasoningQualityAssessmentLLM()(pl.LazyFrame({"r": ["x"]}))
        assert result.value >= 0.8

    def test_the_ceiling_is_five(self):
        result = ReasoningQualityAssessmentLLM()(pl.LazyFrame({"r": ["x" * 5000]}))
        assert result.value == pytest.approx(5.0)

    def test_longer_text_scores_higher_which_is_the_whole_heuristic(self):
        short = ReasoningQualityAssessmentLLM()(pl.LazyFrame({"r": ["x" * 10]})).value
        long = ReasoningQualityAssessmentLLM()(pl.LazyFrame({"r": ["x" * 300]})).value
        assert long > short


def test_empty_and_blank_input_returns_none_rather_than_a_score():
    for frame in (
        pl.LazyFrame({"r": []}, schema={"r": pl.Utf8}),
        pl.LazyFrame({"r": [None, None]}, schema={"r": pl.Utf8}),
        pl.LazyFrame({"r": ["   ", ""]}),
    ):
        result = ReasoningQualityAssessmentLLM()(frame)
        assert result.value is None
