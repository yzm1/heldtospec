"""What `research_source_url_validity` counts, and where it stops counting.

The security half of this metric is covered in
`test_the_ssrf_guard_refuses_each_kind_of_internal_address.py`. This is the
bookkeeping half: the cap that stops one column of URLs becoming a thirteen-hour
run, the tallies a reader uses to see *why* a percentage is what it is, and the
three shapes of "nothing to report" that must not be confused with each other.

Three of these were reached only by hypotheses that turned out to be wrong,
which is worth saying because it is the general lesson of this module. Reading
the code, `checked_count == 0 and skipped_count == 0` looks unreachable -- if
the series is non-empty the loop must increment one of them. It is reachable:
a sources column of nothing but nulls filters down to an empty series and
arrives there with both at zero. Every guess about which branch is dead was
checked before it was believed, and two of them were wrong.

`ResearchSourceHallucinationProxy` is included because its plausibility test
is a chain of four alternatives -- a length, then `Journal`, `Conf`, `Vol` or
any digit -- and a chain of alternatives tested through one of them leaves the
rest dead. The metric warns that it is a placeholder heuristic and not
hallucination detection; that is exactly why the four markers should be
written down, since nobody reading the output can tell which one fired.
"""

from __future__ import annotations

import sys
import types

import polars as pl
import pytest

from heldtospec.metrics.network.source_validation import (
    ResearchSourceHallucinationProxy,
    ResearchSourceUrlValidity,
    _check_url_status,
)


@pytest.fixture
def recorded_requests(monkeypatch):
    """A `requests` whose `head` records and answers, so a public address can
    be followed through the metric without leaving the machine.

    The alternative -- asserting only on refused addresses -- cannot see the
    branch that decides *whether* to refuse, because both answers look the
    same from outside when nothing is ever fetched.
    """
    calls: list[str] = []

    fake = types.SimpleNamespace()

    class _Exceptions:
        class Timeout(Exception):
            pass

        class RequestException(Exception):
            pass

    def head(url, **kwargs):
        calls.append(url)
        return types.SimpleNamespace(status_code=200)

    fake.head = head
    fake.exceptions = _Exceptions
    monkeypatch.setitem(sys.modules, "requests", fake)
    return calls


class TestALiteralPublicAddressIsFollowed:
    """The positive half of the private-host decision.

    Every other test of this guard asserts that something was *not* fetched,
    and a guard that refuses everything satisfies all of them. A literal
    public address resolves without any DNS lookup, so this needs neither the
    network nor a name server.
    """

    def test_it_reaches_the_request(self, recorded_requests):
        assert _check_url_status("http://8.8.8.8/") == 200
        assert recorded_requests == ["http://8.8.8.8/"]

    def test_a_private_one_beside_it_still_does_not(self, recorded_requests):
        assert _check_url_status("http://127.0.0.1/") is None
        assert recorded_requests == []

    def test_the_request_does_not_follow_redirects(self, recorded_requests):
        """A public URL that forwards to an internal one would otherwise walk
        straight past the guard."""
        captured = {}

        def head(url, **kwargs):
            captured.update(kwargs)
            return types.SimpleNamespace(status_code=200)

        sys.modules["requests"].head = head
        _check_url_status("http://8.8.8.8/")

        assert captured["allow_redirects"] is False

    def test_the_timeout_is_passed_through(self, recorded_requests):
        captured = {}

        def head(url, **kwargs):
            captured.update(kwargs)
            return types.SimpleNamespace(status_code=200)

        sys.modules["requests"].head = head
        _check_url_status("http://8.8.8.8/", timeout=11)

        assert captured["timeout"] == 11


class TestTheCapOnHowManyUrlsAreChecked:
    """`max_urls` exists because each check is a blocking request."""

    @staticmethod
    def _frame(count: int) -> pl.LazyFrame:
        return pl.LazyFrame(
            {"sources": [[f"http://8.8.8.8/{i}" for i in range(count)]]}
        )

    def test_exactly_the_cap_is_not_truncation(self, recorded_requests):
        result = ResearchSourceUrlValidity()(
            self._frame(5), allow_network=True, max_urls=5
        )

        assert result.details["truncated"] is False
        assert result.details["total_count"] == 5
        assert len(recorded_requests) == 5

    def test_one_over_it_is(self, recorded_requests):
        result = ResearchSourceUrlValidity()(
            self._frame(6), allow_network=True, max_urls=5
        )

        assert result.details["truncated"] is True
        assert result.details["total_count"] == 6, "the total is what was there"
        assert len(recorded_requests) == 5, "not what was checked"

    def test_one_under_it_is_not(self, recorded_requests):
        result = ResearchSourceUrlValidity()(
            self._frame(4), allow_network=True, max_urls=5
        )

        assert result.details["truncated"] is False


class TestTheTallyOfWhatCameBack:
    """`error_codes` is how a reader tells a dead link from a slow one."""

    @staticmethod
    def _answering(codes: list[int]):
        answers = iter(codes)

        def head(url, **kwargs):
            return types.SimpleNamespace(status_code=next(answers))

        return head

    def test_each_code_is_counted_once_per_occurrence(self, recorded_requests):
        sys.modules["requests"].head = self._answering([200, 404, 404, 500])
        frame = pl.LazyFrame({"sources": [[f"http://8.8.8.8/{i}" for i in range(4)]]})

        result = ResearchSourceUrlValidity()(frame, allow_network=True)

        assert result.details["error_codes"] == {404: 2, 500: 1}
        assert result.details["valid_count"] == 1
        assert result.details["invalid_count"] == 3

    def test_the_counts_and_the_percentage_agree(self, recorded_requests):
        sys.modules["requests"].head = self._answering([200, 404, 404, 500])
        frame = pl.LazyFrame({"sources": [[f"http://8.8.8.8/{i}" for i in range(4)]]})

        result = ResearchSourceUrlValidity()(frame, allow_network=True)
        details = result.details

        assert (
            details["valid_count"] + details["invalid_count"]
            == (details["checked_count"])
        )
        assert sum(details["error_codes"].values()) == details["invalid_count"]
        assert result.value == 25.0


class TestThreeShapesOfNothingToReport:
    """They mean different things and must not collapse into one another."""

    def test_a_column_of_only_nulls_is_vacuously_perfect(self):
        """Nothing was claimed, so nothing is unverified. This is the branch
        that looked unreachable and is not: the filter empties the series and
        both counters arrive at zero."""
        frame = pl.LazyFrame(
            {"sources": pl.Series("sources", [None, None], dtype=pl.Utf8)}
        )

        result = ResearchSourceUrlValidity()(frame, allow_network=True)

        assert result.error is None
        assert result.value == 100.0
        assert result.details["checked_count"] == 0
        assert result.details["skipped_count"] == 0

    def test_a_column_of_unusable_urls_is_not(self, recorded_requests):
        """Something *was* claimed and none of it could be checked. Reporting
        100.0 here would say "all sources valid" about a column where nothing
        was verified at all."""
        frame = pl.LazyFrame({"sources": [["not-a-url", "mailto:a@b.c"]]})

        result = ResearchSourceUrlValidity()(frame, allow_network=True)

        assert result.value is None
        assert "could be checked" in result.error
        assert result.details["skipped_count"] == 2
        assert recorded_requests == []

    def test_the_two_are_distinguishable_from_the_result_alone(self):
        """The property that matters: a consumer must be able to tell them
        apart without knowing what was in the file."""
        empty = ResearchSourceUrlValidity()(
            pl.LazyFrame({"sources": pl.Series("sources", [None], dtype=pl.Utf8)}),
            allow_network=True,
        )
        unusable = ResearchSourceUrlValidity()(
            pl.LazyFrame({"sources": [["not-a-url"]]}), allow_network=True
        )

        assert (empty.value, empty.error) != (unusable.value, unusable.error)

    def test_a_frame_with_no_columns_is_the_third(self):
        result = ResearchSourceUrlValidity()(pl.LazyFrame({}), allow_network=True)

        assert result.value == 100.0
        assert result.details["total_count"] == 0


class TestEachPlausibilityMarkerOnItsOwn:
    """Four alternatives, and a chain tested through one leaves three dead."""

    @staticmethod
    def _percent(citation: str) -> float:
        result = ResearchSourceHallucinationProxy()(
            pl.LazyFrame({"citations": [citation]})
        )
        return result.value

    @pytest.mark.parametrize(
        ("marker", "citation"),
        [
            ("Journal", "Some Journal of Papers"),
            ("Conf", "Some Conf on Papers"),
            ("Vol", "Some Vol of Papers"),
            ("a digit", "Some Paper Title 7"),
        ],
    )
    def test_a_citation_carrying_only_that_marker_is_plausible(
        self, marker: str, citation: str
    ):
        assert self._percent(citation) == 100.0

    def test_a_long_citation_with_none_of_them_is_not(self):
        """Non-vacuity: the markers have to be what decides it, not the
        length alone."""
        assert self._percent("Some Paper Title") == 0.0

    def test_the_length_is_a_second_requirement_not_an_alternative(self):
        """A short citation carrying a marker still fails."""
        assert self._percent("abc1") == 0.0

    @pytest.mark.parametrize(
        ("citation", "plausible"),
        [("1234567890", False), ("12345678901", True)],
        ids=["exactly ten", "eleven"],
    )
    def test_where_the_length_requirement_falls(self, citation: str, plausible: bool):
        """Ten characters is not "over 10". A digit is present in both, so
        length is the only thing that differs."""
        assert self._percent(citation) == (100.0 if plausible else 0.0)

    def test_the_heuristic_is_declared_rather_than_implied(self, caplog):
        """It is a placeholder, and the warning is the only thing that stops
        the number being read as hallucination detection."""
        import logging

        with caplog.at_level(logging.WARNING, logger="heldtospec"):
            self._percent("Some Journal of Papers")

        assert "placeholder heuristic" in caplog.text
        for marker in ("Journal", "Conf", "Vol"):
            assert marker in caplog.text, "the warning names what it looks for"
