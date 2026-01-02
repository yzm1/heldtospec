# tests/unit/test_view_aliases.py

import warnings

import pytest

from quivra.config import AnalysisTask
from quivra.errors import ConfigError
from quivra.views import STRATEGY_ALIASES, get_view_strategy_instance


class TestStrategyAliases:
    """Test strategy alias functionality."""

    def test_alias_mapping_exists(self):
        """Test that STRATEGY_ALIASES is defined with expected mappings."""
        assert isinstance(STRATEGY_ALIASES, dict)
        assert "columns" in STRATEGY_ALIASES
        assert "grouped" in STRATEGY_ALIASES
        assert "aggregate" in STRATEGY_ALIASES
        assert STRATEGY_ALIASES["columns"] == "slice_column_iterative"
        assert STRATEGY_ALIASES["grouped"] == "grouped_column_iterative"
        assert STRATEGY_ALIASES["aggregate"] == "slice_aggregate"

    def test_alias_resolves_to_correct_strategy(self):
        """Test that aliases resolve to the correct strategy instances."""
        # Test 'columns' alias
        strategy = get_view_strategy_instance("columns")
        assert strategy.strategy_name == "slice_column_iterative"

        # Test 'grouped' alias
        strategy = get_view_strategy_instance("grouped")
        assert strategy.strategy_name == "grouped_column_iterative"

        # Test 'aggregate' alias
        strategy = get_view_strategy_instance("aggregate")
        assert strategy.strategy_name == "slice_aggregate"

    def test_canonical_names_still_work(self):
        """Test that canonical strategy names still work."""
        strategies = [
            "column_global",
            "slice_column_iterative",
            "grouped_column_iterative",
            "slice_aggregate",
            "predictor_target_correlation",
        ]

        for strategy_name in strategies:
            strategy = get_view_strategy_instance(strategy_name)
            assert strategy.strategy_name == strategy_name

    def test_deprecated_names_emit_warning(self):
        """Test that using old strategy names emits DeprecationWarning."""
        deprecated_strategies = {
            "slice_column_iterative": "columns",
            "grouped_column_iterative": "grouped",
            "slice_aggregate": "aggregate",
        }

        for old_name, new_name in deprecated_strategies.items():
            with warnings.catch_warnings(record=True) as w:
                warnings.simplefilter("always", DeprecationWarning)
                strategy = get_view_strategy_instance(old_name)

                # Check that a warning was issued
                assert len(w) == 1
                assert issubclass(w[0].category, DeprecationWarning)
                assert old_name in str(w[0].message)
                assert new_name in str(w[0].message)
                assert "deprecated" in str(w[0].message).lower()

                # Strategy should still work
                assert strategy.strategy_name == old_name

    def test_new_aliases_do_not_emit_warning(self):
        """Test that using new aliases does not emit warnings."""
        new_aliases = ["columns", "grouped", "aggregate"]

        for alias in new_aliases:
            with warnings.catch_warnings(record=True) as w:
                warnings.simplefilter("always", DeprecationWarning)
                strategy = get_view_strategy_instance(alias)

                # Check that no deprecation warning was issued
                deprecation_warnings = [
                    warning
                    for warning in w
                    if issubclass(warning.category, DeprecationWarning)
                ]
                assert len(deprecation_warnings) == 0

    def test_invalid_strategy_name_raises_error(self):
        """Test that invalid strategy names raise ConfigError."""
        with pytest.raises(ConfigError) as exc_info:
            get_view_strategy_instance("nonexistent_strategy")

        assert "Unknown view strategy name" in str(exc_info.value)
        assert "nonexistent_strategy" in str(exc_info.value)
        # Should suggest available strategies
        assert "Available" in str(exc_info.value)

    def test_available_strategies_includes_aliases(self):
        """Test that error messages include both canonical names and aliases."""
        try:
            get_view_strategy_instance("invalid_name")
        except ConfigError as e:
            error_msg = str(e)
            # Check that both old and new names are mentioned
            assert "columns" in error_msg
            assert "grouped" in error_msg
            assert "aggregate" in error_msg


class TestConfigModelAliases:
    """Test that config model accepts both old and new strategy names."""

    def test_config_accepts_new_aliases(self):
        """Test that AnalysisTask config accepts new alias names."""
        # Test 'columns' alias
        task1 = AnalysisTask(
            name="test1",
            dataset="data",
            view="columns",
            strategy_options={"column_range": "a,b"},
        )
        assert task1.data_view_strategy == "columns"

        # Test 'grouped' alias
        task2 = AnalysisTask(
            name="test2",
            dataset="data",
            view="grouped",
            strategy_options={"id_col": "id", "order_col": "time"},
        )
        assert task2.data_view_strategy == "grouped"

        # Test 'aggregate' alias
        task3 = AnalysisTask(
            name="test3",
            dataset="data",
            view="aggregate",
            strategy_options={"column_range": "x,y"},
        )
        assert task3.data_view_strategy == "aggregate"

    def test_config_accepts_old_names(self):
        """Test that AnalysisTask config still accepts old strategy names."""
        # Test old names
        task1 = AnalysisTask(
            name="test1",
            dataset="data",
            view="slice_column_iterative",
            strategy_options={"column_range": "a,b"},
        )
        assert task1.data_view_strategy == "slice_column_iterative"

        task2 = AnalysisTask(
            name="test2",
            dataset="data",
            view="grouped_column_iterative",
            strategy_options={"id_col": "id", "order_col": "time"},
        )
        assert task2.data_view_strategy == "grouped_column_iterative"

        task3 = AnalysisTask(
            name="test3",
            dataset="data",
            view="slice_aggregate",
            strategy_options={"column_range": "x,y"},
        )
        assert task3.data_view_strategy == "slice_aggregate"

    def test_config_accepts_column_global(self):
        """Test that column_global (no alias) still works."""
        task = AnalysisTask(
            name="test",
            dataset="data",
            view="column_global",
        )
        assert task.data_view_strategy == "column_global"

    def test_config_accepts_predictor_target_correlation(self):
        """Test that predictor_target_correlation (no alias) still works."""
        task = AnalysisTask(
            name="test",
            dataset="data",
            view="predictor_target_correlation",
            strategy_options={
                "predictor_cols": ["x1", "x2"],
                "target_cols": ["y"],
            },
        )
        assert task.data_view_strategy == "predictor_target_correlation"


class TestBackwardCompatibility:
    """Test that old code continues to work with deprecation warnings."""

    def test_old_config_with_old_names_works(self):
        """Test that existing configs with old names continue to work."""
        # Simulate old configuration
        config_dict = {
            "name": "legacy_task",
            "dataset": "legacy_data",
            "view": "slice_column_iterative",
            "strategy_options": {"column_range": "col1,col5"},
            "default_metrics": [],
        }

        task = AnalysisTask(**config_dict)
        assert task.data_view_strategy == "slice_column_iterative"

        # Strategy resolution should work (with deprecation warning)
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always", DeprecationWarning)
            strategy = get_view_strategy_instance(task.data_view_strategy)

            assert len(w) == 1
            assert strategy.strategy_name == "slice_column_iterative"

    def test_migration_path_from_old_to_new(self):
        """Test that users can migrate from old names to new aliases."""
        # Old config
        old_task = AnalysisTask(
            name="test",
            dataset="data",
            view="slice_column_iterative",
            strategy_options={"column_range": "a,b"},
        )

        # New config with alias
        new_task = AnalysisTask(
            name="test",
            dataset="data",
            view="columns",
            strategy_options={"column_range": "a,b"},
        )

        # Both should resolve to same underlying strategy
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            old_strategy = get_view_strategy_instance(old_task.data_view_strategy)
            new_strategy = get_view_strategy_instance(new_task.data_view_strategy)

            assert old_strategy.strategy_name == new_strategy.strategy_name
            assert old_strategy.strategy_name == "slice_column_iterative"
