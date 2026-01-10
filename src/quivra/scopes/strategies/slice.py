# src/quivra/scopes/strategies/slice.py
from typing import Any, Iterator

import polars as pl
from pydantic import Field

from ...capabilities import ScopeCapability
from ...config import AnalysisTask, BaseScopeOptions
from ...errors import ScopeError
from ...log import logger
from .base import Scope
from .registry import register_scope


class SliceColumnIterativeScopeOptions(BaseScopeOptions):
    column_range: str = Field(
        description="Column range (e.g., 'start_col,end_col') for the slice."
    )


class SliceAggregateScopeOptions(BaseScopeOptions):
    column_range: str | None = Field(
        default=None,
        description="Column range (e.g., 'start_col,end_col') for the aggregate slice. If None, uses all columns.",
    )


class BaseRangeSliceScope(Scope):
    """Base class for strategies that slice by column range."""

    def generate_slices(
        self, df: pl.LazyFrame, task: AnalysisTask, opts: BaseScopeOptions
    ) -> Iterator[tuple[pl.LazyFrame, dict[str, Any]]]:
        # Ensure opts has the required attribute (duck typing or explicit check)
        if not hasattr(opts, "column_range"):
            raise ScopeError(
                f"Internal: Scope '{self.scope_name}' options missing 'column_range'."
            )

        # Type narrowing: we know opts must be one of the range-based option types
        range_opts = opts  # Keep as BaseScopeOptions for type checker
        column_range_str = getattr(opts, "column_range", None)

        if column_range_str:
            logger.info(
                f"Task '{task.name}', {self.scope_name}: Using range '{column_range_str}'."
            )
            # First, get the column range slice
            slice_df = self._get_column_range_slice(df, column_range_str, task.name)
        else:
            logger.debug(
                f"Task '{task.name}', {self.scope_name}: No range specified, using all columns."
            )
            slice_df = df

        # Then apply column filters using helper
        columns_in_range = slice_df.collect_schema().names()
        filtered_columns = self.resolve_columns(
            slice_df,
            range_opts.columns,
            range_opts.exclude_columns,
            column_subset=columns_in_range,
        )

        if not filtered_columns:
            logger.warning(
                f"Task '{task.name}', Scope '{self.scope_name}': "
                f"Column filters resulted in no columns from range '{column_range_str}'. "
                f"No metrics will be computed."
            )
            # Yield empty dataframe
            slice_df = slice_df.select([])
        elif len(filtered_columns) < len(columns_in_range):
            # Some columns were filtered out, select only remaining ones
            slice_df = slice_df.select(filtered_columns)
            logger.debug(
                f"Task '{task.name}': Filtered from {len(columns_in_range)} to {len(filtered_columns)} columns"
            )

        meta = {
            "scope": self.scope_name,
            "task_name": task.name,
            "column_range_applied": column_range_str,
            "columns_after_filter": len(filtered_columns),
        }
        yield slice_df, meta


@register_scope("column_range")
class SliceColumnIterativeScope(BaseRangeSliceScope):
    scope_name = "column_range"
    options_model = SliceColumnIterativeScopeOptions
    provides_capabilities: set[ScopeCapability] = {
        ScopeCapability.ACCEPTS_COLUMN_RANGE_SLICING,
        ScopeCapability.ITERATES_OVER_COLUMNS,
    }

    def validate_options_against_schema(
        self, opts: BaseScopeOptions, _available_columns: list[str], _task_name: str
    ) -> None:
        if not isinstance(opts, SliceColumnIterativeScopeOptions):
            raise TypeError(
                "Internal error: incorrect options type for SliceColumnIterative."
            )

    def generate_slices(
        self, df: pl.LazyFrame, task: AnalysisTask, opts: BaseScopeOptions
    ) -> Iterator[tuple[pl.LazyFrame, dict[str, Any]]]:
        if not isinstance(opts, SliceColumnIterativeScopeOptions):
            raise ScopeError(
                "Internal: options type mismatch for SliceColumnIterative."
            )

        column_range_str = getattr(opts, "column_range", None)
        if column_range_str:
            slice_df = self._get_column_range_slice(df, column_range_str, task.name)
        else:
            slice_df = df

        # Resolve columns
        columns_in_range = slice_df.collect_schema().names()
        filtered_columns = self.resolve_columns(
            slice_df,
            opts.columns,
            opts.exclude_columns,
            column_subset=columns_in_range,
        )

        if not filtered_columns:
            logger.warning(
                f"Task '{task.name}', Scope '{self.scope_name}': "
                f"Column filters resulted in no columns. No slices generated."
            )
            return

        # Iterate over each column and yield a slice
        for col in filtered_columns:
            col_df = slice_df.select(col)
            meta = {
                "scope": self.scope_name,
                "task_name": task.name,
                "column_range_applied": column_range_str,
                "column": col,
            }
            yield col_df, meta


@register_scope("table")
class SliceAggregateScope(BaseRangeSliceScope):
    scope_name = "table"
    options_model = SliceAggregateScopeOptions
    provides_capabilities: set[ScopeCapability] = {
        ScopeCapability.ACCEPTS_COLUMN_RANGE_SLICING,
        ScopeCapability.PROVIDES_AGGREGATE_SLICE,
    }

    def validate_options_against_schema(
        self, opts: BaseScopeOptions, _available_columns: list[str], _task_name: str
    ) -> None:
        if not isinstance(opts, SliceAggregateScopeOptions):
            raise TypeError(
                "Internal error: incorrect options type for SliceAggregate."
            )
