# src/quivra/scopes/strategies/grouped.py
import logging
from typing import Any, Iterator

import polars as pl
from pydantic import AliasChoices, Field

from ...capabilities import ScopeCapability
from ...config import AnalysisTask, BaseScopeOptions
from ...errors import ConfigError, ScopeError
from ...log import logger
from ..helpers import add_slice_key, maybe_rechunk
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
        self,
        parsed_options: BaseScopeOptions,
        available_columns: list[str],
        task_name: str,
    ) -> None:
        opts = parsed_options
        if not isinstance(opts, GroupedColumnIterativeScopeOptions):
            raise ScopeError(
                "Internal: options type mismatch for GroupedColumnIterativeScope."
            )
        if opts.group_by not in available_columns:
            raise ConfigError(
                f"Task '{task_name}', {self.scope_name}: group_by '{opts.group_by}' not in {available_columns}"
            )
        if opts.order_by not in available_columns:
            raise ConfigError(
                f"Task '{task_name}', {self.scope_name}: order_by '{opts.order_by}' not in {available_columns}"
            )

    def generate_slices(
        self, df: pl.LazyFrame, task: AnalysisTask, opts: BaseScopeOptions
    ) -> Iterator[tuple[pl.LazyFrame, dict[str, Any]]]:
        if not isinstance(opts, GroupedColumnIterativeScopeOptions):
            raise ScopeError(
                "Internal: options type mismatch for GroupedColumnIterativeScope."
            )
        logger.info(
            f"Task '{task.name}', {self.scope_name}: Group by '{opts.group_by}', order by '{opts.order_by}'."
        )

        # Apply column filters using helper, protecting structural columns
        structural_cols = {opts.group_by, opts.order_by}
        final_columns = self.resolve_columns(
            df,
            opts.columns,
            opts.exclude_columns,
            protected_columns=structural_cols,
        )
        # Apply filtering
        df_filtered = df.select(final_columns)

        try:
            # 1. Get unique groups
            groups_df = (
                df_filtered.select(opts.group_by).unique().sort(opts.group_by).collect()
            )

            if groups_df.is_empty():
                logger.warning(
                    f"Task '{task.name}', {self.scope_name}: No groups found. No slices."
                )
                return

            group_keys = groups_df[opts.group_by].to_list()

            for g_val in group_keys:
                # 2. Filter by group(s)
                slice_df = df_filtered.filter(pl.col(opts.group_by).eq_missing(g_val))
                # Optimize memory layout after filtering
                slice_df = maybe_rechunk(slice_df)
                # 3. Sort by order_by
                slice_df = slice_df.sort(opts.order_by)

                meta = add_slice_key(
                    {
                        "scope": self.scope_name,
                        "task_name": task.name,
                        "group_by": opts.group_by,
                        "group_value": g_val,
                        "order_by": opts.order_by,
                    },
                    opts.group_by,
                    g_val,
                    scope_name=self.scope_name,
                    task_name=task.name,
                )
                yield slice_df, meta

        except Exception as e:
            logger.error(f"Error iterating groups: {e}", exc_info=True)
            raise ScopeError(
                f"Task '{task.name}', {self.scope_name}: Error: {e}"
            ) from e
