"""`how: outer` must keep working without tripping Polars' deprecation.

Polars renamed `outer` to `full` in 0.20.29 and warns on every use of the old
name. HeldToSpec's config schema only accepted `outer`, and `dag.py` passed it
straight through, so under `-W error::DeprecationWarning` - which CI commonly
turns on - an outer join failed outright:

    DataJoinError: Dataset 'd', Join a.k <-> b.k: Unexpected error during
    join. Error: use of `how='outer'` should be replaced with `how='full'`.

So this was a live failure for warnings-as-errors users, not only a future one
for whenever Polars drops the old spelling.

Both spellings are now accepted in config and normalised to `full` before
reaching Polars, so existing configs keep loading and new ones can use the
name Polars documents.
"""

import warnings

import polars as pl
import pytest

from heldtospec.config import DataSourceDefinition, JoinRule
from heldtospec.dag import build_dataset


@pytest.fixture
def two_files(tmp_path, monkeypatch):
    pl.DataFrame({"k": [1, 2], "x": [10, 20]}).write_csv(tmp_path / "a.csv")
    pl.DataFrame({"k": [2, 3], "y": [99, 98]}).write_csv(tmp_path / "b.csv")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _dataset(how):
    return DataSourceDefinition(
        name="d",
        files=[
            {"alias": "a", "path": "a.csv"},
            {"alias": "b", "path": "b.csv"},
        ],
        join=[{"left": "a.k", "right": "b.k", "how": how}],
    )


class TestNormalisation:
    @pytest.mark.parametrize(
        "configured,expected",
        [
            ("outer", "full"),
            ("full", "full"),
            ("inner", "inner"),
            ("left", "left"),
            ("right", "right"),
            ("cross", "cross"),
            ("semi", "semi"),
            ("anti", "anti"),
        ],
    )
    def test_polars_how_maps_only_outer(self, configured, expected):
        assert JoinRule(left="a.k", right="b.k", how=configured).polars_how == expected

    def test_both_spellings_are_accepted_by_the_schema(self):
        for how in ("outer", "full"):
            assert JoinRule(left="a.k", right="b.k", how=how).how == how

    def test_an_unknown_join_type_is_still_rejected(self):
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            JoinRule(left="a.k", right="b.k", how="sideways")


class TestEndToEnd:
    def test_outer_join_emits_no_deprecation_warning(self, two_files):
        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            build_dataset(_dataset("outer")).collect()

    def test_outer_and_full_produce_identical_results(self, two_files):
        outer = build_dataset(_dataset("outer")).collect().sort("k")
        full = build_dataset(_dataset("full")).collect().sort("k")
        assert outer.equals(full)

    def test_outer_join_keeps_unmatched_rows_from_both_sides(self, two_files):
        """Assert the join semantics, not just that it ran."""
        result = build_dataset(_dataset("outer")).collect()
        assert result.height == 3, f"expected 1+2+3 unioned, got {result.height} rows"

    def test_inner_join_is_unaffected(self, two_files):
        result = build_dataset(_dataset("inner")).collect()
        assert result.height == 1, "only k=2 is common to both files"


class TestEverySemanticIsPinned:
    """The five join types whose *names* were tested but whose meaning was not.

    `TestNormalisation` checks that each configured spelling maps to the right
    `polars_how`. That is a check on a mapping: it passes whether or not Polars
    still means by `anti` what it meant when the mapping was written. Only
    `inner`, `outer` and `full` were asserted end to end.

    With `a.k = [1, 2]` and `b.k = [2, 3]`, `semi` and `anti` both return a
    single row, so the keys are asserted rather than the count -- a
    count-only test passes with the two swapped, which is the one confusion
    worth guarding against here.
    """

    def _keys(self, how):
        return sorted(build_dataset(_dataset(how)).collect()["k"].to_list())

    def test_left_keeps_every_row_of_the_left_frame(self, two_files):
        assert self._keys("left") == [1, 2]

    def test_right_keeps_every_row_of_the_right_frame(self, two_files):
        assert self._keys("right") == [2, 3]

    def test_semi_keeps_left_rows_that_matched(self, two_files):
        assert self._keys("semi") == [2], "semi keeps the matched key, not the odd one"

    def test_anti_keeps_left_rows_that_did_not_match(self, two_files):
        assert self._keys("anti") == [1], "anti keeps the unmatched key"

    def test_semi_and_anti_are_not_the_same_join(self, two_files):
        """Both return one row from this fixture; only the key tells them
        apart."""
        assert self._keys("semi") != self._keys("anti")

    def test_cross_pairs_every_row_with_every_row(self, two_files):
        result = build_dataset(_dataset("cross")).collect()
        assert result.height == 4, "2 rows x 2 rows"

    def test_every_accepted_spelling_has_a_semantic_test_here(self):
        """Derived from the schema, so a join type added later has to be given
        a meaning here rather than only a name in TestNormalisation."""
        from typing import get_args

        import heldtospec.config.models as models

        accepted = set(get_args(models.JoinRule.model_fields["how"].annotation))
        covered = {
            "inner",
            "left",
            "right",
            "full",
            "outer",
            "cross",
            "semi",
            "anti",
        }
        assert accepted <= covered, (
            f"join type(s) with no end-to-end test: {sorted(accepted - covered)}"
        )
