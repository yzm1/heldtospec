# src/quivra/scopes/strategies/grouped.py
from typing import Any, Iterator

import polars as pl
from pydantic import AliasChoices, Field

from ...capabilities import ScopeCapability
from ...config import AnalysisTask, BaseScopeOptions
from ...errors import ConfigError, ScopeError
from ...log import logger
from .base import Scope
from .registry import register_scope


class GroupedColumnIterativeScopeOptions(BaseScopeOptions):
    group_by: str = Field(
        description="Column name to group by.",
        validation_alias=AliasChoices("group_by", "id_col"),
    )
    order_by: str = Field(
        description="Column name to order by within each group.",
        validation_alias=AliasChoices("order_by", "order_col"),
    )


@register_scope("per_group")
class GroupedColumnIterativeScope(Scope):
    scope_name = "per_group"
    options_model = GroupedColumnIterativeScopeOptions
    provides_capabilities: set[ScopeCapability] = {
        ScopeCapability.ACCEPTS_DATASOURCE_GROUPING,
        ScopeCapability.ACCEPTS_DATASOURCE_ORDERING,
        ScopeCapability.ITERATES_OVER_COLUMNS,
    }

    def validate_options_against_schema(
        self, opts: BaseScopeOptions, avail_cols: list[str], task_name: str
    ) -> None:
        if not isinstance(opts, GroupedColumnIterativeScopeOptions):
            raise TypeError(
                "Internal error: incorrect options type for GroupedColumnIterative."
            )
        if opts.group_by not in avail_cols:
            raise ConfigError(
                f"Task '{task_name}', {self.scope_name}: group_by '{opts.group_by}' not in {avail_cols}"
            )
        if opts.order_by not in avail_cols:
            raise ConfigError(
                f"Task '{task_name}', {self.scope_name}: order_by '{opts.order_by}' not in {avail_cols}"
            )

    def generate_slices(
        self, df: pl.LazyFrame, task: AnalysisTask, opts: BaseScopeOptions
    ) -> Iterator[tuple[pl.LazyFrame, dict[str, Any]]]:
        if not isinstance(opts, GroupedColumnIterativeScopeOptions):
            raise ScopeError(
                "Internal: options type mismatch for GroupedColumnIterative."
            )
        logger.info(
            f"Task '{task.name}', {self.scope_name}: Group by '{opts.group_by}', order by '{opts.order_by}'."
        )

        # Apply column filters using helper, protecting structural columns
        structural_cols = {opts.group_by, opts.order_by}
        final_columns = self.resolve_columns(
            df, opts.columns, opts.exclude_columns, protected_columns=structural_cols
        )

        if len(final_columns) == len(structural_cols):
            logger.warning(
                f"Task '{task.name}', Scope '{self.scope_name}': "
                f"Column filters excluded all non-structural columns. "
                f"Only structural columns ({structural_cols}) will be present."
            )

        # Select filtered columns
        # Instead of yielding one wide dataframe, we iterate over data columns
        # to fulfill ITERATES_OVER_COLUMNS capability

        data_columns = [
            c for c in final_columns if c != opts.group_by and c != opts.order_by
        ]

        if not data_columns:
            logger.warning(
                f"Task '{task.name}', {self.scope_name}: No data columns found to iterate over."
            )
            return

        for col in data_columns:
            # We must include the grouping/ordering columns in the slice
            # so the metric can perform the aggregation/window function
            select_cols = [opts.group_by]
            if opts.order_by != opts.group_by:
                select_cols.append(opts.order_by)
            select_cols.append(col)

            df_slice = df.select(select_cols)

            yield (
                df_slice,
                {
                    "scope": self.scope_name,
                    "group_by": opts.group_by,
                    "order_by": opts.order_by,
                    "column": col,
                    "task_name": task.name,
                },
            )
