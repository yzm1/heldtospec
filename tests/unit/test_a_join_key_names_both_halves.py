"""A join key is `alias.column`, and both halves have to be there.

Two decisions in `dag.py` that mutation left alive. The module is otherwise
well held -- 22 of 24 -- and these are the parts nothing asked about.

`_split_join_key` refuses a key missing either half:

    if not alias or not column:

`or` becoming `and` refuses only a key missing *both*, so `.cust_id` and
`orders.` are accepted. Neither names a column the frame has, so the run
fails later, further from the config line that caused it and with a message
about a missing alias rather than a malformed key. This is the same shape as
the half-empty `column_range` guard in `scopes/strategies/base.py`: a
two-clause validation that only ever fires on the empty-on-both-sides case.

The second decision is about work, not correctness. A dataset with one file
has nothing to parallelise, so the executor is not handed to `resilience.map`
at all; `len(files) > 1` becoming `>=` submits the single load to a pool and
waits for it. The saving is small and the property is exact, which makes it
worth pinning: an optimisation nobody checks is an optimisation that quietly
stops applying.
"""

from __future__ import annotations

from concurrent.futures import Executor

import polars as pl
import pytest

from heldtospec.config.models import DataSourceDefinition, FileSource
from heldtospec.dag import _split_join_key, build_dataset
from heldtospec.errors import ConfigError


class TestSplittingAJoinKey:
    def test_a_well_formed_key_splits(self):
        assert _split_join_key("orders.cust_id", "Left") == ("orders", "cust_id")

    def test_a_column_containing_a_dot_keeps_its_dots(self):
        """Split once from the left: the alias cannot contain a dot, a column
        can."""
        assert _split_join_key("orders.a.b", "Left") == ("orders", "a.b")

    @pytest.mark.parametrize(
        ("key", "missing"),
        [(".cust_id", "alias"), ("orders.", "column"), (".", "both")],
        ids=["no-alias", "no-column", "neither"],
    )
    def test_a_key_missing_either_half_is_refused(self, key, missing):
        with pytest.raises(ConfigError, match="non-empty parts"):
            _split_join_key(key, "Left")

    def test_a_key_with_no_dot_at_all_is_refused(self):
        with pytest.raises(ConfigError, match="alias.column"):
            _split_join_key("cust_id", "Left")

    def test_the_message_says_which_side_it_was(self):
        """`Left` or `Right` is the only thing distinguishing two otherwise
        identical complaints in one join rule."""
        with pytest.raises(ConfigError, match="Right join key"):
            _split_join_key(".cust_id", "Right")


class SpyExecutor(Executor):
    """Records whether anything was submitted to it."""

    def __init__(self) -> None:
        self.submissions = 0

    def submit(self, fn, /, *args, **kwargs):  # pragma: no cover - see below
        self.submissions += 1
        from concurrent.futures import Future

        future: Future = Future()
        future.set_result(fn(*args, **kwargs))
        return future

    def map(self, fn, *iterables, timeout=None, chunksize=1):
        self.submissions += 1
        return map(fn, *iterables)


class TestTheExecutorIsOnlyUsedWhenThereIsSomethingToParallelise:
    @pytest.fixture
    def two_files(self, tmp_path):
        for name in ("a", "b"):
            pl.DataFrame({"id": [1, 2], name: [1.0, 2.0]}).write_parquet(
                tmp_path / f"{name}.parquet"
            )
        return tmp_path

    def test_a_single_file_dataset_does_not_touch_the_executor(self, two_files):
        spy = SpyExecutor()
        definition = DataSourceDefinition(
            name="d",
            files=[FileSource(alias="a", path=str(two_files / "a.parquet"))],
        )

        build_dataset(definition, executor=spy)

        assert spy.submissions == 0, (
            "a one-file dataset was submitted to a pool it cannot benefit from"
        )

    def test_a_two_file_dataset_does(self, two_files):
        """The other half, so "not used" is about the single file rather than
        about the executor never being used at all."""
        spy = SpyExecutor()
        definition = DataSourceDefinition(
            name="d",
            files=[
                FileSource(alias="a", path=str(two_files / "a.parquet")),
                FileSource(alias="b", path=str(two_files / "b.parquet")),
            ],
        )

        build_dataset(definition, executor=spy)

        assert spy.submissions > 0, "a two-file dataset ignored the executor"
