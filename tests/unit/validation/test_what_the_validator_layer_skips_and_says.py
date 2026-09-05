"""Rows `validate_results` refuses to judge, and what an unknown name reports.

Two survivors in `validation/validators.py`, both about cases that are easy to
assume cannot happen.

**A metric with no name.** `validate_results` skips a result row whose
`metric` key is missing, not a string, or empty. The guard is a disjunction
and only the missing-key case was covered -- where every clause holds at once
and an `and` behaves like the `or`. An empty name is the case that separates
them, and it matters because an outcome carries its result row forward:
everything downstream keys reports, groupings and exit codes on the metric
name, so a nameless outcome is one nothing can attribute or act on. Skipping
it is the only answer that stays coherent.

**An unknown validator name.** The `KeyError` lists what *is* available, which
is the whole value of the message -- a user who wrote `min_value` instead of
`min` needs to see the real names, not just that theirs was wrong. Mutation
replaced the list with the word "none" in every case, leaving a message that
is grammatical, plausible, and useless.
"""

from __future__ import annotations

import pytest

from heldtospec.validation.builtin_validators import MinValidator
from heldtospec.validation.validators import (
    ValidatorRegistry,
    get_default_validator_registry,
    validate_results,
)

#: Any validator that would definitely produce an outcome if it were reached.
ALWAYS_FAILS = MinValidator(min_value=1_000_000)


class TestARowWithNoUsableMetricName:
    """Skipped outright, even when a validator matches the key."""

    @pytest.mark.parametrize(
        ("label", "row"),
        [
            ("missing", {"value": 1}),
            ("empty string", {"metric": "", "value": 1}),
            ("not a string", {"metric": 42, "value": 1}),
            ("none", {"metric": None, "value": 1}),
        ],
    )
    def test_no_outcome_is_produced(self, label: str, row: dict):
        """The validator is registered under the row's own key, so reaching
        the row would produce a failure. Nothing comes back."""
        validators = {row.get("metric"): ALWAYS_FAILS}  # type: ignore[dict-item]

        assert validate_results([row], validators) == [], label

    def test_a_named_row_beside_it_is_still_judged(self):
        """Non-vacuity: skipping is per row, not a refusal of the batch."""
        rows = [
            {"metric": "", "value": 1},
            {"metric": "row_count", "value": 1},
        ]

        outcomes = validate_results(rows, {"row_count": ALWAYS_FAILS})

        assert len(outcomes) == 1
        assert outcomes[0][0]["metric"] == "row_count"

    def test_a_row_with_no_validator_is_skipped_too(self):
        """The other reason nothing comes back, kept distinct from the one
        above so a failure says which guard fired."""
        assert validate_results([{"metric": "row_count", "value": 1}], {}) == []


class TestAskingForAValidatorThatDoesNotExist:
    def test_the_error_lists_what_is_available(self):
        registry = get_default_validator_registry()

        with pytest.raises(KeyError) as raised:
            registry.create("min_value")

        message = str(raised.value)
        assert "min_value" in message, "the name that was asked for"
        for known in registry.list_validators():
            assert known in message, f"{known!r} is available and unlisted"

    def test_the_default_registry_actually_has_some(self):
        """Non-vacuity: an empty registry makes the loop above assert nothing,
        and the message would read "Available: none" quite correctly."""
        assert len(get_default_validator_registry().list_validators()) >= 4

    def test_an_empty_registry_says_none_rather_than_nothing(self):
        """The fallback the `or` is there for. Left as a trailing colon, the
        message reads as though the list were cut off."""
        with pytest.raises(KeyError) as raised:
            ValidatorRegistry().create("min")

        assert "none" in str(raised.value)
