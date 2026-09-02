# src/heldtospec/scopes/strategies/global_scope.py
from typing import Any, Iterator

import polars as pl

from ...capabilities import ScopeCapability
from ...config import AnalysisTask, BaseScopeOptions
from ...log import logger
from .base import Scope
from .registry import register_scope


class ColumnGlobalScopeOptions(BaseScopeOptions):
    pass


@register_scope("each_column")
class ColumnGlobalScope(Scope):
    scope_name = "each_column"
    options_model = ColumnGlobalScopeOptions
    provides_capabilities: set[ScopeCapability] = {
        ScopeCapability.PROVIDES_FULL_DATASOURCE,
        ScopeCapability.ITERATES_OVER_COLUMNS,
    }

    def validate_options_against_schema(
        self,
        _parsed_options: BaseScopeOptions,
        _available_columns: list[str],
        _task_name: str,
    ) -> None:
        pass

    def generate_slices(
        self, df: pl.LazyFrame, task: AnalysisTask, opts: BaseScopeOptions
    ) -> Iterator[tuple[pl.LazyFrame, dict[str, Any]]]:
        # Apply column filters using helper
        filtered_columns = self.resolve_columns(df, opts.columns, opts.exclude_columns)

        if not filtered_columns:
            logger.warning(
                f"Task '{task.name}', Scope '{self.scope_name}': "
                f"Column filters resulted in no columns. No metrics will be computed."
            )
            # Yield empty dataframe to maintain consistent behavior
            yield (
                df.select([]),
                {"scope": self.scope_name, "task_name": task.name},
            )
            return

        # Select only filtered columns
        df_filtered = df.select(filtered_columns)

        logger.info(
            f"Task '{task.name}', Scope '{self.scope_name}': "
            f"Yielding full DataFrame with {len(filtered_columns)} columns."
        )
        yield df_filtered, {"scope": self.scope_name, "task_name": task.name}
