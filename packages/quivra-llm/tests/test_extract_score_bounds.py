"""Ordinary prose must not become a judge score.

`_extract_score` accepted a `scale` argument, documented it as "Expected scale
(default 10)", and never referenced it in the body. Its last pattern matches a
number *anywhere* in the text, so with nothing bounding the result::

    "In 2024 the response was rewritten entirely"  ->  2024.0

A judge score of 2024 out of 10 is not a near miss - it is a fabricated
measurement, and it gates like any other number.

The bound deliberately applies **only** to that last, ambiguous pattern.
`llm_judge` never exposes `scale`, so everything reaching here uses the default
of 10; bounding the explicit `"Score: 85"` form as well would silently turn
every score from a 0-100 judge prompt into `None` - trading one bug for a wider
one. These tests pin both halves of that decision.
"""

import pytest

from quivra_llm.llm_judge import _extract_score


class TestProseIsNotAScore:
    def test_a_year_in_prose_is_rejected(self):
        assert _extract_score("In 2024 the response was rewritten entirely") is None

    def test_a_large_number_in_prose_is_rejected(self):
        assert _extract_score("the model produced 500 tokens of filler") is None

    @pytest.mark.parametrize(
        "text", ["No score found", "", "unable to judge", "N/A"]
    )
    def test_text_with_no_number_still_returns_none(self, text):
        assert _extract_score(text) is None


class TestExplicitScoresAreTakenAtTheirWord:
    """The narrow fix: an explicitly named score is never bounds-checked."""

    def test_an_explicit_score_above_the_default_scale_survives(self):
        """A 0-100 judge prompt must keep working - `llm_judge` never passes
        `scale`, so bounding this form would break every such caller."""
        assert _extract_score("Score: 85") == 85.0
        assert _extract_score("Rating: 92.5") == 92.5

    def test_a_bare_leading_number_above_the_scale_survives(self):
        assert _extract_score("11") == 11.0

    def test_an_explicit_fraction_survives(self):
        assert _extract_score("85/100") == 85.0


class TestTheScaleArgumentIsActuallyUsed:
    """It was documented and inert; these fail if it goes inert again."""

    def test_a_wider_scale_admits_a_number_the_default_rejects(self):
        text = "roughly 40 percent of answers were acceptable"
        assert _extract_score(text, scale=10) is None
        assert _extract_score(text, scale=100) == 40.0

    def test_a_narrower_scale_rejects_what_the_default_admits(self):
        text = "about 7 of them were fine"
        assert _extract_score(text, scale=10) == 7.0
        assert _extract_score(text, scale=5) is None


def test_the_documented_ambiguity_is_still_present_and_still_documented():
    """An in-range number in prose is still mistaken for a score. The fix
    narrows this; it does not remove it, and the docstring says so - if someone
    solves it properly, this test should be deleted along with that paragraph."""
    assert _extract_score("I cannot evaluate this because there are 3 missing fields") == 3.0
    assert "does not eliminate it" in _extract_score.__doc__


def test_the_case_the_package_relies_on_still_works():
    assert _extract_score("I would rate this 7 out of 10") == 7.0
