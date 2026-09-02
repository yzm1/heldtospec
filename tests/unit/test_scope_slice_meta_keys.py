"""A grouping column named after a results-frame key overwrote it.

`grouped.py` and `partitioned.py` each wrote `opts.group_by: g_val` into the
slice metadata *after* the fixed keys, so a data source with a column named
`scope` or `task_name` silently replaced them. Grouping by a column called
`scope`:

    task  metric                  column  value  scope  group_value
    t     column_null_percentage  amount  0.0    A      A
    t     column_null_percentage  amount  0.0    B      B

`scope` is part of the documented results contract and is read by the output
plugins and by the history store (`attributes={"scope": ...}`), so the
corruption travels beyond the table.
"""

import polars as pl
import pytest

from heldtospec.config import AnalysisTask, DataSourceDefinition, FileSource, RootConfig
from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.scopes.helpers import RESERVED_SLICE_META, add_slice_key


class TestAddSliceKey:
    def test_an_ordinary_column_is_recorded(self):
        meta = add_slice_key(
            {"scope": "per_group"},
            "region",
            "EU",
            scope_name="per_group",
            task_name="t",
        )
        assert meta["region"] == "EU"
        assert meta["scope"] == "per_group"

    @pytest.mark.parametrize("reserved", sorted(RESERVED_SLICE_META))
    def test_a_reserved_key_is_not_overwritten(self, reserved):
        meta = add_slice_key(
            {reserved: "original"},
            reserved,
            "group value",
            scope_name="per_group",
            task_name="t",
        )
        assert meta[reserved] == "original"

    def test_the_collision_is_announced(self, caplog):
        with caplog.at_level("WARNING"):
            add_slice_key({}, "scope", "A", scope_name="per_group", task_name="t")
        assert "collides with a reserved" in caplog.text

    def test_an_existing_non_reserved_key_is_also_protected(self):
        meta = add_slice_key(
            {"group_value": "first"},
            "group_value",
            "second",
            scope_name="per_group",
            task_name="t",
        )
        assert meta["group_value"] == "first"

    def test_the_reserved_set_matches_the_results_contract(self):
        """These are the columns `output/processing.py` builds the frame from."""
        assert {
            "scope",
            "task_name",
            "column",
            "metric",
            "value",
        } <= RESERVED_SLICE_META


def _cfg(tmp_path, group_column):
    discover_and_load_all_metrics()
    csv = tmp_path / "d.csv"
    pl.DataFrame(
        {group_column: ["A", "A", "B"], "ts": [1, 2, 1], "amount": [10.0, 20.0, 30.0]}
    ).write_csv(csv)
    return RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="d", files=[FileSource(alias="main", path=str(csv))]
            )
        ],
        analysis_tasks=[
            AnalysisTask(
                name="t",
                dataset="d",
                scope="per_group",
                scope_options={"group_by": group_column, "order_by": "ts"},
                columns={"amount": ["column_null_percentage"]},
            )
        ],
    )


class TestTheResultsFrameKeepsItsOwnColumns:
    def test_grouping_by_a_column_named_scope_leaves_scope_intact(self, tmp_path):
        from heldtospec.cli import run_pipeline

        df, _, _ = run_pipeline(_cfg(tmp_path, "scope"))
        assert set(df["scope"].to_list()) == {"per_group"}, (
            f"the scope column holds {df['scope'].to_list()}"
        )

    def test_the_group_value_is_still_reachable(self, tmp_path):
        """The fix must not lose the grouping information, only relocate it."""
        from heldtospec.cli import run_pipeline

        df, _, _ = run_pipeline(_cfg(tmp_path, "scope"))
        assert set(df["group_value"].to_list()) == {"A", "B"}

    def test_an_ordinary_group_column_still_appears_in_the_frame(self, tmp_path):
        from heldtospec.cli import run_pipeline

        df, _, _ = run_pipeline(_cfg(tmp_path, "region"))
        assert "region" in df.columns
        assert set(df["region"].to_list()) == {"A", "B"}
        assert set(df["scope"].to_list()) == {"per_group"}


class TestEveryScopeNamesItselfTheSameWay:
    """`windowed.py` alone wrote `view_strategy` instead of `scope`, the
    vocabulary of the pre-refactor "views" design. The results frame is built
    from these keys, so a windowed run produced no `scope` column at all, and
    `cli/runner.py` filed every windowed result in history as "global"."""

    def _strategy_sources(self):
        import pathlib

        root = pathlib.Path("src/heldtospec/scopes/strategies")
        return {
            p.name: p.read_text(encoding="utf-8")
            for p in sorted(root.glob("*.py"))
            if p.name not in {"__init__.py", "base.py", "registry.py"}
        }

    def test_no_strategy_uses_the_old_view_strategy_key(self):
        offenders = [
            name
            for name, src in self._strategy_sources().items()
            if '"view_strategy"' in src
        ]
        assert not offenders, f"strategies still emitting view_strategy: {offenders}"

    def test_every_strategy_emits_a_scope_key(self):
        missing = [
            name
            for name, src in self._strategy_sources().items()
            if '"scope":' not in src
        ]
        assert not missing, f"strategies that never set a scope key: {missing}"


class TestTheWindowedScopeAppearsInTheResultsFrame:
    @pytest.fixture
    def windowed_cfg(self, tmp_path):
        import datetime as dt

        discover_and_load_all_metrics()
        path = tmp_path / "w.parquet"
        pl.DataFrame(
            {
                "ts": [dt.datetime(2024, 1, 1, h) for h in (0, 2, 5)],
                "amount": [10.0, 20.0, 30.0],
            }
        ).write_parquet(path)
        return RootConfig(
            data_sources=[
                DataSourceDefinition(
                    name="d", files=[FileSource(alias="main", path=str(path))]
                )
            ],
            analysis_tasks=[
                AnalysisTask(
                    name="t",
                    dataset="d",
                    scope="windowed",
                    scope_options={"timestamp_col": "ts", "window_size": "2h"},
                    # An *aggregate* metric, because `windowed` provides
                    # PROVIDES_FULL_DATASOURCE and not ITERATES_OVER_COLUMNS.
                    # This fixture used to declare `columns={"amount": [...]}`,
                    # a pairing the evaluator can never run: it dispatches on
                    # capability, so a windowed task lands in
                    # `_evaluate_slice_aggregate`, which has no per-column path.
                    # The assertions below are about slice metadata rather than
                    # about the metric, so the invalid pairing went unnoticed
                    # until plan-time validation started rejecting it outright.
                    checks=["row_count"],
                )
            ],
        )

    def test_the_frame_has_a_scope_column(self, windowed_cfg):
        from heldtospec.cli import run_pipeline

        df, _, _ = run_pipeline(windowed_cfg)
        assert "scope" in df.columns, f"columns are {df.columns}"

    def test_it_names_the_scope(self, windowed_cfg):
        from heldtospec.cli import run_pipeline

        df, _, _ = run_pipeline(windowed_cfg)
        assert set(df["scope"].to_list()) == {"windowed"}

    def test_the_window_bounds_are_still_carried(self, windowed_cfg):
        """The fix must not drop what the scope is actually for."""
        from heldtospec.cli import run_pipeline

        df, _, _ = run_pipeline(windowed_cfg)
        assert "window_start" in df.columns
        assert "window_end" in df.columns
        # Assert the window count, not the row count. `df.height == 3` happened
        # to hold under the old fixture and conflates two things: how many
        # windows the scope produced, which is what this test is about, and how
        # many records each window emits, which is finding 411's problem.
        assert df["window_start"].n_unique() == 3


class TestDeclaredCapabilitiesMatchBehaviour:
    """`column_range` had `ITERATES_OVER_COLUMNS` commented out as "Removed
    based on test expectation (yields 1 slice)". It yields one slice per
    column, and restoring the capability breaks no test."""

    def _slices(self):
        from heldtospec.config import AnalysisTask
        from heldtospec.scopes.strategies.slice import (
            SliceColumnIterativeScope,
            SliceColumnIterativeScopeOptions,
        )

        df = pl.DataFrame({"a": [1, 2], "b": [3, 4], "c": [5, 6]}).lazy()
        task = AnalysisTask(
            name="t", dataset="d", scope="column_range", checks=["row_count"]
        )
        opts = SliceColumnIterativeScopeOptions(column_range="a,c")
        return list(SliceColumnIterativeScope().generate_slices(df, task, opts))

    def test_it_yields_one_slice_per_column(self):
        slices = self._slices()
        assert [s[0].collect_schema().names() for s in slices] == [["a"], ["b"], ["c"]]

    def test_it_declares_that_it_iterates_over_columns(self):
        from heldtospec.capabilities import ScopeCapability
        from heldtospec.scopes.strategies.slice import SliceColumnIterativeScope

        assert (
            ScopeCapability.ITERATES_OVER_COLUMNS
            in SliceColumnIterativeScope.provides_capabilities
        )

    def test_the_aggregate_sibling_still_yields_one_slice(self):
        """The distinction the two classes exist to draw."""
        from heldtospec.capabilities import ScopeCapability
        from heldtospec.config import AnalysisTask
        from heldtospec.scopes.strategies.slice import (
            SliceAggregateScope,
            SliceAggregateScopeOptions,
        )

        df = pl.DataFrame({"a": [1, 2], "b": [3, 4]}).lazy()
        task = AnalysisTask(name="t", dataset="d", scope="table", checks=["row_count"])
        slices = list(
            SliceAggregateScope().generate_slices(
                df, task, SliceAggregateScopeOptions()
            )
        )
        assert len(slices) == 1
        assert (
            ScopeCapability.ITERATES_OVER_COLUMNS
            not in SliceAggregateScope.provides_capabilities
        )

    def test_a_scope_that_iterates_columns_declares_it(self):
        """Static drift guard across every registered scope."""
        from heldtospec.capabilities import ScopeCapability
        from heldtospec.scopes.strategies.registry import _SCOPE_REGISTRY

        iterating = {
            "each_column",
            "column_global",
            "columns",
            "per_group",
            "grouped",
            "grouped_column_iterative",
            "column_range",
        }
        missing = [
            name
            for name, cls in _SCOPE_REGISTRY.items()
            if name in iterating
            and ScopeCapability.ITERATES_OVER_COLUMNS not in cls.provides_capabilities
        ]
        assert not missing, f"scopes that iterate columns but do not say so: {missing}"
