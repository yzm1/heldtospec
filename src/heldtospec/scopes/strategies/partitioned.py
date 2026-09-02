# src/heldtospec/scopes/strategies/partitioned.py
import logging
from typing import Any, Iterator

import polars as pl
from pydantic import Field

from ...capabilities import ScopeCapability
from ...config import AnalysisTask, BaseScopeOptions
from ...errors import ConfigError, ScopeError
from ...log import logger
from ..helpers import add_slice_key, maybe_rechunk
from .base import Scope
from .registry import register_scope


class PartitionedScopeOptions(BaseScopeOptions):
    partition_by: str = Field(
        description="Column name to partition by.",
    )


@register_scope("partitioned")
class PartitionedScope(Scope):
    scope_name = "partitioned"
    options_model = PartitionedScopeOptions
    provides_capabilities: set[ScopeCapability] = {
        ScopeCapability.PROVIDES_AGGREGATE_SLICE,
    }

    def validate_options_against_schema(
        self,
        parsed_options: BaseScopeOptions,
        available_columns: list[str],
        task_name: str,
    ) -> None:
        opts = parsed_options
        if not isinstance(opts, PartitionedScopeOptions):
            raise ScopeError("Internal: options type mismatch for PartitionedScope.")

        if opts.partition_by not in available_columns:
            raise ConfigError(
                f"Task '{task_name}', {self.scope_name}: partition_by column '{opts.partition_by}' not found in dataset."
            )

    def generate_slices(
        self, df: pl.LazyFrame, task: AnalysisTask, opts: BaseScopeOptions
    ) -> Iterator[tuple[pl.LazyFrame, dict[str, Any]]]:
        if not isinstance(opts, PartitionedScopeOptions):
            raise ScopeError("Internal: options type mismatch for PartitionedScope.")

        logger.info(
            f"Task '{task.name}', {self.scope_name}: Partitioning by '{opts.partition_by}'."
        )

        # Apply column filters if any
        final_columns = self.resolve_columns(
            df,
            opts.columns,
            opts.exclude_columns,
            protected_columns={opts.partition_by},
        )
        df_filtered = df.select(final_columns)

        try:
            # Collect unique partition keys
            # We collect to a Series first to avoid converting a massive list to Python objects immediately
            partition_keys_series = (
                df_filtered.select(opts.partition_by)
                .unique()
                .sort(opts.partition_by)
                .collect()
                .get_column(opts.partition_by)
            )

            if partition_keys_series.len() == 0:
                logger.warning(
                    f"Task '{task.name}', {self.scope_name}: No unique keys found for '{opts.partition_by}'. No slices generated."
                )
                return

            # Warn on high cardinality (e.g. > 10k partitions might be slow to dispatch as separate tasks)
            if partition_keys_series.len() > 10000:
                logger.warning(
                    f"Task '{task.name}', {self.scope_name}: High cardinality partition detected "
                    f"({partition_keys_series.len()} keys). "
                    f"This will generate {partition_keys_series.len()} separate metric evaluations."
                )

            # Iterate over the Series directly
            for p_val in partition_keys_series:
                if logger.isEnabledFor(logging.DEBUG):
                    logger.debug("Processing partition: %s", p_val)

                # Create a lazy filter for this partition
                p_df = df_filtered.filter(pl.col(opts.partition_by).eq_missing(p_val))
                # Optimize memory layout after filtering
                p_df = maybe_rechunk(p_df)

                meta = add_slice_key(
                    {
                        "scope": self.scope_name,
                        "task_name": task.name,
                        "partition_value": p_val,
                    },
                    opts.partition_by,
                    p_val,
                    scope_name=self.scope_name,
                    task_name=task.name,
                )
                yield p_df, meta

        except Exception as e:
            logger.error(f"Error during partitioned iteration: {e}", exc_info=True)
            raise ScopeError(
                f"Task '{task.name}', {self.scope_name}: Error processing partitions: {e}"
            ) from e
