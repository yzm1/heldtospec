"""Three decisions in the shared scope base, each of which changes the slice.

`scopes/strategies/base.py` is inherited by all seventeen registered scopes, so
a fault here is not one metric answering wrongly -- it is every metric in the
task answering about data the configuration did not describe. That is the
worst shape this project records, and the module is otherwise well held: a
mutation baseline killed 24 of 27. The three survivors are these.

The middle one is the reason this file exists:

    self._parse_and_validate_options_structure(task_config.scope_options or {}, ...)

`or` becoming `and` yields `{}` for a task that *has* options. Every
`columns`, `exclude_columns`, `group_by` and `column_range` is then silently
dropped and the scope builds its default slice instead. Nothing errors,
because a scope with no options is a legitimate configuration -- so the run
succeeds, over the wrong columns, and reports numbers that are right about the
wrong thing.
"""

from __future__ import annotations

import polars as pl
import pytest

from heldtospec.config.models import AnalysisTask
from heldtospec.errors import ConfigError
from heldtospec.scopes.strategies import get_scope

FRAME = pl.LazyFrame({"id": [1, 2], "value1": [1.0, 2.0], "value2": [3.0, 4.0]})
COLUMNS = ["id", "value1", "value2"]


class TestTheOptionsSurviveTheLookup:
    def test_a_configured_column_filter_reaches_the_scope(self):
        """The options a task declares must be the options the scope sees."""
        task = AnalysisTask(
            name="t",
            dataset="s",
            scope="each_column",
            checks=["column_mean"],
            scope_options={"columns": ["value1"]},
        )

        options = get_scope("each_column").get_validated_options(task, COLUMNS)

        assert options.columns == ["value1"], (
            f"the scope was given {options.columns!r}; a dropped filter means "
            "every metric runs over the wrong columns and nothing says so"
        )

    def test_an_exclusion_reaches_the_scope_too(self):
        task = AnalysisTask(
            name="t",
            dataset="s",
            scope="each_column",
            checks=["column_mean"],
            scope_options={"exclude_columns": ["id"]},
        )

        options = get_scope("each_column").get_validated_options(task, COLUMNS)

        assert options.exclude_columns == ["id"]

    def test_a_task_with_no_options_still_validates(self):
        """The control. `or {}` exists for this case, so it has to keep
        working -- otherwise the fix for the case above could simply be to
        require options."""
        task = AnalysisTask(
            name="t", dataset="s", scope="each_column", checks=["column_mean"]
        )

        options = get_scope("each_column").get_validated_options(task, COLUMNS)

        assert options.columns is None
        assert options.exclude_columns is None


class TestTheErrorNamesTheScopeTheUserWrote:
    """An option error has to be greppable in the config that caused it."""

    def _refuse(self, configured: str) -> str:
        task = AnalysisTask(
            name="t",
            dataset="s",
            scope=configured,
            checks=["column_mean"],
            scope_options={"column_range": "not-two-columns"},
        )
        with pytest.raises(ConfigError) as excinfo:
            get_scope(configured).get_validated_options(task, COLUMNS)
        return str(excinfo.value)

    def test_an_alias_is_named_and_resolved(self):
        """The defect this branch was written for: the message named only the
        canonical scope, so a user grepping their config for the name in the
        error found nothing. `slice_column_iterative` is an alias of
        `column_range`, and both belong in the message -- the one they wrote,
        and the one the documentation indexes on."""
        message = self._refuse("slice_column_iterative")

        assert "'slice_column_iterative'" in message, message
        assert "alias of 'column_range'" in message, message

    def test_the_canonical_name_is_not_called_an_alias_of_itself(self):
        """`configured_scope and configured_scope != scope_name` becoming `or`
        makes every message claim an alias, including this one -- and for a
        task that named no scope at all the label reads "'None' (alias of
        ...)", which sends the reader looking for a scope called None."""
        message = self._refuse("column_range")

        assert "'column_range'" in message, message
        assert "alias of" not in message, message


class TestAHalfEmptyColumnRangeIsRefused:
    """The runtime guard behind the config-time one.

    `test_scope_column_range_format_is_validated.py` covers the options model,
    which refuses a malformed range before the run. This is the second line of
    defence in the slicing code itself, reachable by a caller that builds a
    scope directly, and `not start or not end` becoming `and` means only a
    range that is empty on *both* sides is refused.
    """

    @pytest.mark.parametrize("value", [",value2", "value1,", ","])
    def test_a_range_missing_one_end_is_refused(self, value):
        """Matched on the specific complaint, not merely on ConfigError.

        A range naming an empty column also fails further down, where the
        lookup cannot find `''` -- and that error mentions `column_range` too.
        Matching the type, or the words "column_range", passes under the
        mutation just as well as under the fix; only the sentence this guard
        writes distinguishes them.
        """
        scope = get_scope("column_range")

        with pytest.raises(ConfigError, match="Start/end column names empty"):
            scope._get_column_range_slice(FRAME, value, "t")

    def test_a_complete_range_is_accepted(self):
        """So that "refused" is about the missing end rather than about every
        range."""
        scope = get_scope("column_range")

        sliced = scope._get_column_range_slice(FRAME, "value1,value2", "t")

        assert sliced.collect_schema().names() == ["value1", "value2"]
