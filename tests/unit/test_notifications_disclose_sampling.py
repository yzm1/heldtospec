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


class TestWhichKindOfSamplingIsReported:
    """A run-level sample and a source-level one are different claims.

    `sampling_notice` prefers the run-level description when both are present,
    and `sampling.get("run") or {}` is what makes that preference. Turning the
    `or` into an `and` discards a run flag that *is* set and falls through to
    the sources branch, so a run that read 50 rows of everything is announced
    as "Sampled sources: orders" -- naming which tables were sampled and not
    that the whole run was.

    The existing tests cover a run-level notice and a sources-level one
    separately, and both still pass under that mutation: the first because it
    has no sources to fall through to, the second because it has no run flag
    to lose. Only a result carrying **both** tells them apart, which is also
    the shape a real sampled run produces.
    """

    @staticmethod
    def _notice(sampling: dict) -> str | None:
        from types import SimpleNamespace

        from heldtospec.output.processing import sampling_notice

        return sampling_notice(SimpleNamespace(metadata={"sampling": sampling}))

    def test_a_run_flag_wins_over_the_source_list(self):
        notice = self._notice(
            {
                "run": {"strategy": "random", "size": 50},
                "sources": {"orders": {}, "customers": {}},
            }
        )

        assert notice is not None
        assert notice.startswith("Sampled run:")
        assert "orders" not in notice

    def test_the_run_notice_carries_the_strategy_and_the_size(self):
        """The two facts a reader needs to judge how much to trust the run."""
        notice = self._notice({"run": {"strategy": "head", "size": 1000}})

        assert "head" in notice
        assert "1000" in notice

    def test_without_a_run_flag_the_sources_are_named(self):
        notice = self._notice({"sources": {"orders": {}, "customers": {}}})

        assert notice.startswith("Sampled sources:")
        assert "customers, orders" in notice, "named, and in a stable order"

    def test_the_two_notices_are_distinguishable(self):
        """Stated as a pair, because the failure is one becoming the other."""
        run = self._notice({"run": {"strategy": "head", "size": 10}})
        sources = self._notice({"sources": {"orders": {}}})

        assert run != sources
        assert run.startswith("Sampled run:")
        assert sources.startswith("Sampled sources:")

    def test_both_say_the_data_was_not_read_whole(self):
        """The part that must survive whichever branch runs: the sentence
        exists to stop a green run being read as a full one."""
        for sampling in (
            {"run": {"strategy": "head", "size": 10}},
            {"sources": {"orders": {}}},
        ):
            assert "did not read the whole dataset" in self._notice(sampling)

    def test_an_empty_sampling_block_is_not_a_sampled_run(self):
        assert self._notice({}) is None
