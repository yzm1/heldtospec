"""Which node a document path selects, and what a check then asserts about it.

`document.py` validates JSON, YAML and TOML files by selecting nodes with a
deterministic JSONPath subset and asserting things about what comes back. It
measured 68 of 90 at a reach of two test files, and `docs/TESTING_STRATEGY.md`
names its failure mode: **a path expression matching the wrong node.**

That is the quietest failure this module can have. A check that selects the
wrong node still runs, still reports, and still passes -- against data the
author never meant to check. Nothing distinguishes it from a check that
worked, which is why the grammar is pinned selector by selector here rather
than through one representative path.

Two clusters, and they fail in opposite directions.

**The grammar decides what is refused.** The subset is deliberately small --
no recursive descent, filters, slices or unions -- because those "would be
accepted with surprising semantics", as the parser's own docstring puts it. A
loosened guard does not reject less; it *accepts* more, and silently, by
reading an unsupported selector as something it resembles. `$[aa]` becoming an
empty key is the shape: no error, a path that selects nothing, and a check
that passes because there was nothing to fail.

**The assertions decide what is accepted.** `min`, `max`, `min_length` and
`max_length` are each written as "not the right kind of value, *or* outside the
bound", and every one of those comparisons sits at a boundary a config author
chooses deliberately: `min: 5` on a version field is written by somebody who
means five is allowed.
"""

from __future__ import annotations

import pytest

from heldtospec.config.models import DocumentCheck
from heldtospec.document import (
    _display_value,
    _evaluate_check,
    _is_number,
    select_document_values,
)
from heldtospec.errors import ConfigError

DOCUMENT = {
    "app": {"versions": [10, 20, 30]},
    "key with spaces": 1,
    "rows": [{"id": 1}, {"id": 2}],
    "flag": True,
    "text": "hello",
    "score": float("nan"),
}


class TestWhichNodeIsSelected:
    """One row per selector, because one path exercises one of them."""

    @pytest.mark.parametrize(
        ("path", "expected"),
        [
            ("$", [DOCUMENT]),
            ("$.app.versions[0]", [10]),
            ("$.app.versions[2]", [30]),
            ("$.app.versions[*]", [10, 20, 30]),
            ("$['key with spaces']", [1]),
            ('$["key with spaces"]', [1]),
            ("$.rows[*].id", [1, 2]),
        ],
        ids=[
            "root",
            "first index",
            "last index",
            "wildcard over a list",
            "single-quoted key",
            "double-quoted key",
            "wildcard then key",
        ],
    )
    def test_the_selector_reaches_its_node(self, path: str, expected):
        assert select_document_values(DOCUMENT, path) == expected

    def test_an_index_past_the_end_selects_nothing(self):
        """Three elements, index three. The bound is `<`, and widening it
        reads one past the end -- an `IndexError` out of a config check."""
        assert select_document_values(DOCUMENT, "$.app.versions[3]") == []

    def test_the_last_index_still_selects(self):
        """Non-vacuity for the row above: the bound must admit the last
        element, or every trailing index silently selects nothing."""
        assert select_document_values(DOCUMENT, "$.app.versions[2]") == [30]

    def test_a_key_that_is_not_there_selects_nothing(self):
        assert select_document_values(DOCUMENT, "$.absent") == []

    def test_an_index_into_something_that_is_not_a_list(self):
        assert select_document_values(DOCUMENT, "$.text[0]") == []

    def test_a_wildcard_over_an_object_takes_its_values(self):
        assert select_document_values({"a": 1, "b": 2}, "$[*]") == [1, 2]


class TestWhatTheGrammarRefuses:
    """Refusing is the feature. Accepting quietly is the failure."""

    @pytest.mark.parametrize(
        ("path", "why"),
        [
            ("app.versions", "no root"),
            ("$.", "a dot with no key"),
            ("$[", "an unclosed bracket"),
            ("$[aa]", "an unquoted word"),
            ("$[-1]", "a negative index"),
            ("$..app", "recursive descent"),
            ("$[1:2]", "a slice"),
            ("$[?(@.id)]", "a filter"),
            ("$[0,1]", "a union"),
        ],
    )
    def test_an_unsupported_selector_is_an_error(self, path: str, why: str):
        """Not a path that selects nothing -- an error. A rejected selector
        that quietly became an empty key would give the check no values, and a
        check with no values and no assertions passes."""
        with pytest.raises(ConfigError):
            select_document_values(DOCUMENT, path)

    def test_the_error_names_the_path(self):
        """A config with several checks needs to say which one is wrong."""
        with pytest.raises(ConfigError, match=r"\$\[aa\]"):
            select_document_values(DOCUMENT, "$[aa]")

    def test_an_unquoted_word_is_not_read_as_a_key(self):
        """The specific mutation this guards. `$[aa]` has two characters whose
        first and last agree, so a loosened quote check treats it as a quoted
        key and strips the ends -- yielding the empty key, no error, and a
        check that passes over nothing."""
        with pytest.raises(ConfigError, match="Unsupported bracket selector"):
            select_document_values(DOCUMENT, "$[aa]")


class TestWhereEachBoundFalls:
    """A bound a config author writes is a bound they mean."""

    DOC = {"n": 5, "s": "hello", "arr": [1, 2, 3]}

    def _outcome(self, **kwargs):
        return _evaluate_check(self.DOC, DocumentCheck(**kwargs))

    @pytest.mark.parametrize(
        ("kwargs", "passes"),
        [
            ({"path": "$.n", "min": 5}, True),
            ({"path": "$.n", "min": 6}, False),
            ({"path": "$.n", "max": 5}, True),
            ({"path": "$.n", "max": 4}, False),
            ({"path": "$.s", "min_length": 5}, True),
            ({"path": "$.s", "min_length": 6}, False),
            ({"path": "$.arr", "max_length": 3}, True),
            ({"path": "$.arr", "max_length": 2}, False),
        ],
        ids=[
            "min at the value",
            "min above it",
            "max at the value",
            "max below it",
            "min_length at the length",
            "min_length above it",
            "max_length at the length",
            "max_length below it",
        ],
    )
    def test_the_bound_includes_its_own_value(self, kwargs: dict, passes: bool):
        assert self._outcome(**kwargs).passed is passes

    def test_a_failure_says_what_was_expected_and_seen(self):
        outcome = self._outcome(path="$.n", min=6)

        assert "expected number >= 6" in outcome.failures[0]
        assert "observed 5" in outcome.failures[0]


class TestABoundOnTheWrongKindOfValue:
    """Each bound is "not the right kind, *or* outside it". Both halves fail."""

    DOC = {"n": 5, "s": "hello", "score": float("nan")}

    def _outcome(self, **kwargs):
        return _evaluate_check(self.DOC, DocumentCheck(**kwargs))

    def test_a_numeric_bound_on_a_string_fails(self):
        """Turning that `or` into an `and` would require the value to be both
        a non-number and out of range -- so a string would satisfy `min: 1`
        by not being comparable to it."""
        assert self._outcome(path="$.s", min=1).passed is False

    def test_a_length_bound_on_a_number_fails(self):
        assert self._outcome(path="$.n", min_length=1).passed is False

    def test_contains_on_a_non_string_fails(self):
        assert self._outcome(path="$.n", contains="5").passed is False

    def test_matches_on_a_non_string_fails(self):
        assert self._outcome(path="$.n", matches="5").passed is False

    def test_the_same_assertions_pass_on_the_right_kind(self):
        """Non-vacuity for all four: they must be failing on the kind, not on
        everything."""
        assert self._outcome(path="$.n", min=1).passed is True
        assert self._outcome(path="$.s", min_length=1).passed is True
        assert self._outcome(path="$.s", contains="ell").passed is True
        assert self._outcome(path="$.s", matches="^h").passed is True

    def test_a_nan_satisfies_no_bound(self):
        """The defect `_is_comparable_number` was written for: every
        comparison against NaN is False, so `value < min` and `value > max`
        both reported no failure and a NaN passed both bounds."""
        assert self._outcome(path="$.score", min=0, max=100).passed is False


class TestABooleanIsNotANumber:
    """`True` is an `int` in Python and is not a number in a document."""

    def test_a_boolean_fails_a_number_type_check(self):
        outcome = _evaluate_check(
            {"flag": True}, DocumentCheck(path="$.flag", type="number")
        )

        assert outcome.passed is False

    def test_and_passes_a_boolean_one(self):
        outcome = _evaluate_check(
            {"flag": True}, DocumentCheck(path="$.flag", type="boolean")
        )

        assert outcome.passed is True

    @pytest.mark.parametrize(
        ("value", "is_number"),
        [(1, True), (1.5, True), (True, False), (False, False), ("1", False)],
        ids=repr,
    )
    def test_the_predicate_directly(self, value, is_number: bool):
        assert _is_number(value) is is_number


class TestWhatTheReportShows:
    """`actual` is what a reader compares against the assertion."""

    @pytest.mark.parametrize(
        ("values", "shown"),
        [([], None), ([5], 5), ([5, 6], [5, 6])],
        ids=["nothing", "one value", "several"],
    )
    def test_one_value_is_shown_alone(self, values, shown):
        """A single selected value is reported as itself rather than as a
        one-element list, and several are reported as a list. Collapsing those
        two makes `actual` mean different things for the same check depending
        on the document."""
        assert _display_value(values) == shown

    def test_a_path_selecting_nothing_with_assertions_fails(self):
        outcome = _evaluate_check({}, DocumentCheck(path="$.absent", min=1))

        assert outcome.passed is False
        assert outcome.failures == ["path selected no values"]

    def test_but_exists_false_is_satisfied_by_nothing(self):
        """`exists: false` is the one assertion an absent path satisfies."""
        outcome = _evaluate_check({}, DocumentCheck(path="$.absent", exists=False))

        assert outcome.passed is True

    def test_exists_true_is_not(self):
        outcome = _evaluate_check({}, DocumentCheck(path="$.absent", exists=True))

        assert outcome.passed is False
        assert "expected exists=True" in outcome.failures[0]
