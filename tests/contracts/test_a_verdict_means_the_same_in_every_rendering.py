"""The verdict vocabulary is written down four times; nothing held them together.

`Verdict` in `grader.py` is the working definition. The user guide, the design
note and the ODCS RFC each restate it for a different reader, and a restatement
is a copy: add a state, update one table, and the other two describe a tool that
does not exist. The RFC is the worst place for that to happen, because it is the
document a standards body would be asked to act on.

It had already happened. The RFC listed three states that are not verdicts where
the code has four -- `unassessed`, the state a clause gets when the witness
itself failed, was missing. Nothing was wrong with the code and nothing was
wrong with the guide; the two simply stopped agreeing, quietly, and the only
reader who would have noticed is one holding both open at once.

So the renderings check each other. This is the same shape as the register
pinning a verdict to a clause digest: a fact recorded in two places is only
trustworthy while something fails when they diverge.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from heldtospec.contracts.clauses import ClauseKind
from heldtospec.contracts.prove.grader import ACTIONABLE, Verdict

REPO_ROOT = Path(__file__).resolve().parents[2]

#: Every prose surface that restates the vocabulary. A doc added here without
#: the full set fails, which is the point: the cost of a new rendering should
#: be paid when it is written, not by the reader who trusts it later.
RENDERINGS = (
    "docs/CONTRACT_PROVE.md",
    "docs/DESIGN_CONTRACT_SOUNDNESS.md",
    "docs/rfc/odcs-clause-soundness.md",
)


def declared_verdicts() -> set[str]:
    return {
        value
        for name, value in vars(Verdict).items()
        if not name.startswith("_") and isinstance(value, str)
    }


def rendered_in(path: str) -> set[str]:
    """Verdicts named in backticks, which is how every doc writes them."""
    text = (REPO_ROOT / path).read_text(encoding="utf-8")
    return {
        value
        for value in declared_verdicts()
        if re.search(rf"`{re.escape(value)}`", text)
    }


class TestTheVocabularyAgreesEverywhere:
    def test_the_code_declares_the_ten_states_the_design_describes(self):
        """Guard on the guard: if `Verdict` were emptied, every test below
        would pass by comparing nothing to nothing."""
        assert len(declared_verdicts()) == 10

    @pytest.mark.parametrize("doc", RENDERINGS)
    def test_no_state_is_missing_from_a_rendering(self, doc):
        missing = declared_verdicts() - rendered_in(doc)

        assert missing == set(), (
            f"{doc} does not mention {sorted(missing)}. A reader of this "
            "document would not know the state exists."
        )

    @pytest.mark.parametrize("doc", RENDERINGS)
    def test_no_rendering_invents_a_state(self, doc):
        """The other direction. A doc promising a verdict the tool cannot
        produce is worse than one omitting a real state: the reader looks for
        it in output that will never contain it."""
        text = (REPO_ROOT / doc).read_text(encoding="utf-8")
        plausible = set(re.findall(r"`([a-z]+_?[a-z]+)`", text))
        verdict_shaped = {
            word
            for word in plausible
            if word.endswith(("ed", "ous", "ained", "uted"))
            or word in {"sound", "undefended"}
        }

        invented = verdict_shaped - declared_verdicts() - _KNOWN_PROSE_WORDS

        assert invented == set(), (
            f"{doc} writes {sorted(invented)} in verdict style. Either it is a "
            "verdict and belongs in `Verdict`, or it should not be set in "
            "backticks where a reader will read it as one."
        )

    def test_every_actionable_state_is_a_declared_one(self):
        """`ACTIONABLE` decides what fails a gate. A typo there would silently
        drop a defect class out of the count."""
        assert declared_verdicts() >= ACTIONABLE


#: Words that read as verdicts but are ordinary prose or field names. Listed
#: rather than pattern-matched away, so adding one is a decision someone makes
#: on purpose.
_KNOWN_PROSE_WORDS = {
    "enforced",
    "expected_verdict",
    "answered_by",
    "required",
    "severity",
    "skipped",
    "warn",
    "failures",
    "relationships",
    "accepted_values",
    "documented",
}


class TestTheClauseKindsAgreeToo:
    def test_the_design_note_describes_every_kind_the_code_enumerates(self):
        """The operator table in the design note is the only place a reader can
        learn what can be counterexampled. A kind added to `ClauseKind` and not
        to the table is a promise the tool grades and the docs never mention."""
        text = (REPO_ROOT / "docs/DESIGN_CONTRACT_SOUNDNESS.md").read_text(
            encoding="utf-8"
        )
        kinds = {kind.value for kind in ClauseKind}

        # `range_min`/`range_max` are described as one row about bounds, and
        # the inert-check and validity kinds are covered as the tiers they came
        # from rather than by name.
        exempt = {"range_min", "range_max", "inert_check", "min_validity", "expr"}
        missing = {k for k in kinds - exempt if k not in text}

        assert missing == set(), sorted(missing)
