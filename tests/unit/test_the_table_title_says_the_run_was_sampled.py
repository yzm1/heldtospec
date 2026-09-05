"""The banner that says a gate saw part of the data, and the parquet options.

Two remaining decisions in `output/plugins.py`.

The banner first. A sampled run once produced a clean exit over 1% of a
10,005-row file with nothing in the terminal to say so; the fact went into the
JSON envelope, which a person reading a table never opens. The table title
carries it now, in one of two forms -- a whole-run sample names its strategy
and size, a per-source sample names the sources -- and which form appears is
decided by:

    run = sampling.get("run") or {}

`or` becoming `and` yields `{}` for a run that *was* sampled whole, so the
title falls through to the per-source branch and announces "SAMPLED sources:"
with nothing after it. The word SAMPLED survives, which is why a test looking
only for that word would not notice.

The parquet options are the same shape one level down. `compression_level`
and `row_group_size` are forwarded only when set; drop the `not` and they are
forwarded only when *unset*, as `None`, so a configured level is silently
replaced by whatever Polars defaults to. Asserted on the call rather than on
the bytes, because the bytes of a differently-compressed parquet are not
something a test can read a level back out of.
"""

from __future__ import annotations

from unittest.mock import patch

import polars as pl
import pytest

from heldtospec.api import ValidationResult
from heldtospec.output.plugins import ParquetOutput, StdoutOutput

FRAME = pl.DataFrame({"metric": ["row_count"], "value": [100]})


def render(metadata: dict | None, capsys) -> str:
    """The rendered table, with its wrapping undone.

    Rich fits the title to the table's width, and this frame is two columns
    wide, so "(SAMPLED sources: customers, orders)" arrives split across three
    lines. Collapsing whitespace asserts on what the title *says* rather than
    on the terminal width it happened to be rendered at -- a test that matched
    the raw text would break the day a column was added.
    """
    result = ValidationResult(results=FRAME)
    if metadata is not None:
        result.metadata = metadata
    StdoutOutput().write(result, {})
    return " ".join(capsys.readouterr().out.split())


class TestTheSampledBanner:
    def test_a_whole_run_sample_names_its_strategy_and_size(self, capsys):
        output = render(
            {"sampling": {"run": {"strategy": "head", "size": 1000}}}, capsys
        )

        assert "SAMPLED: head, 1000 rows" in output, output

    def test_a_per_source_sample_names_the_sources(self, capsys):
        output = render(
            {"sampling": {"sources": {"orders": {"size": 10}, "customers": {}}}},
            capsys,
        )

        assert "SAMPLED sources: customers, orders" in output, output

    def test_the_two_forms_are_not_interchangeable(self, capsys):
        """`sampling.get("run") or {}` becoming `and` sends a whole-run sample
        down the per-source branch, where it announces "SAMPLED sources:" with
        nothing after it. The word SAMPLED survives either way."""
        output = render(
            {"sampling": {"run": {"strategy": "head", "size": 1000}}}, capsys
        )

        assert "SAMPLED sources:" not in output, output

    def test_an_unsampled_run_says_nothing_about_sampling(self, capsys):
        """The control. A banner that always appears says nothing."""
        assert "SAMPLED" not in render({}, capsys)

    def test_a_run_with_no_metadata_at_all_still_renders(self, capsys):
        assert "row_count" in render(None, capsys)


class TestTheParquetOptionsReachPolars:
    """Forwarded only when set -- and only when set."""

    def _captured_kwargs(self, config, tmp_path):
        seen: dict = {}

        def spy(self, path, **kwargs):
            # Records and writes nothing. Calling a real parquet writer here
            # re-enters the patched method and recurses; the plugin has
            # already created the file through `create_with_mode`, so there is
            # nothing this has to leave behind.
            seen.update(kwargs)

        with patch.object(pl.LazyFrame, "sink_parquet", spy):
            ParquetOutput().write(
                ValidationResult(results=FRAME),
                {"path": str(tmp_path / "r.parquet"), **config},
            )
        return seen

    def test_a_configured_level_is_forwarded(self, tmp_path):
        kwargs = self._captured_kwargs({"compression_level": 7}, tmp_path)

        assert kwargs.get("compression_level") == 7, kwargs

    def test_a_configured_row_group_size_is_forwarded(self, tmp_path):
        kwargs = self._captured_kwargs({"row_group_size": 5000}, tmp_path)

        assert kwargs.get("row_group_size") == 5000, kwargs

    @pytest.mark.parametrize("option", ["compression_level", "row_group_size"])
    def test_an_unset_option_is_not_forwarded_as_none(self, option, tmp_path):
        """Passing `None` is not the same as not passing it: Polars would
        take it as the value rather than falling back to its default."""
        kwargs = self._captured_kwargs({}, tmp_path)

        assert option not in kwargs, kwargs
