from typing import Any, Iterator

import polars as pl
from pydantic import AliasChoices, Field

from ...capabilities import ScopeCapability
from ...config import AnalysisTask, BaseScopeOptions
from ...errors import ConfigError, ScopeError
from ...log import logger
from ..helpers import maybe_rechunk
from .base import Scope
from .registry import register_scope


class PredictorTargetCorrelationScopeOptions(BaseScopeOptions):
    predictor_cols: list[str] = Field(min_length=1)
    target_cols: list[str] = Field(min_length=1)
    group_by: list[str] = Field(
        default_factory=list, validation_alias=AliasChoices("group_by", "group_by_cols")
    )


@register_scope("correlation")
class PredictorTargetCorrelationScope(Scope):
    scope_name = "correlation"
    options_model = PredictorTargetCorrelationScopeOptions
    provides_capabilities: set[ScopeCapability] = {
        ScopeCapability.PROVIDES_PREDICTOR_TARGET_PAIR,
        ScopeCapability.ACCEPTS_DATASOURCE_GROUPING,
    }

    def validate_options_against_schema(
        self, opts: BaseScopeOptions, avail_cols: list[str], task_name: str
    ) -> None:
        if not isinstance(opts, PredictorTargetCorrelationScopeOptions):
            raise TypeError(
                "Internal error: incorrect options type for PredictorTargetCorrelation."
            )
        missing = [
            c
            for c in opts.predictor_cols + opts.target_cols + opts.group_by
            if c not in avail_cols
        ]
        if missing:
            raise ConfigError(
                f"Task '{task_name}', {self.scope_name}: Missing columns specified in scope_options: {missing} (available: {avail_cols})"
            )

    def generate_slices(
        self, df: pl.LazyFrame, task: AnalysisTask, opts: BaseScopeOptions
    ) -> Iterator[tuple[tuple[pl.LazyFrame, pl.Series], dict[str, Any]]]:
        if not isinstance(opts, PredictorTargetCorrelationScopeOptions):
            raise ScopeError(
                "Internal: options type mismatch for PredictorTargetCorrelation."
            )
        logger.info(
            f"Task '{task.name}', {self.scope_name}: Preds={opts.predictor_cols}, Targets={opts.target_cols}, Groups={opts.group_by}"
        )

        group_keys_list: list[Any] = [None]
        if opts.group_by:
            # Collect and sort unique group keys
            group_keys_df = (
                df.select(opts.group_by).unique().sort(opts.group_by).collect()
            )
            if group_keys_df.is_empty():
                logger.warning(
                    f"Task '{task.name}', {self.scope_name}: No unique group keys found for {opts.group_by}. No slices generated."
                )
                return
            if len(opts.group_by) == 1:
                group_keys_list = group_keys_df[opts.group_by[0]].to_list()
            else:
                group_keys_list = [tuple(row) for row in group_keys_df.iter_rows()]

        for grp_key_val in group_keys_list:
            meta = {"scope": self.scope_name, "task_name": task.name}
            grp_df = df

            if opts.group_by:
                current_group_keys = (
                    grp_key_val if isinstance(grp_key_val, tuple) else (grp_key_val,)
                )
                filter_expr = pl.lit(True)
                for i, key_col in enumerate(opts.group_by):
                    filter_expr &= pl.col(key_col).eq_missing(current_group_keys[i])

                grp_df = df.filter(filter_expr)
                # Optimize memory layout after filtering
                grp_df = maybe_rechunk(grp_df)
                meta.update(dict(zip(opts.group_by, current_group_keys, strict=False)))

            # Optimization: Materialize group data once to avoid repeated scans per target column
            try:
                # Collect all needed columns at once
                needed_cols = list(set(opts.predictor_cols + opts.target_cols))
                # Materialize
                pdf = grp_df.select(needed_cols).collect()

                # Create LazyFrame for predictors (backed by in-memory data)
                X = pdf.lazy().select(opts.predictor_cols)

                for t_col_idx, t_col in enumerate(opts.target_cols):
                    # Extract y directly from memory
                    y = pdf.get_column(t_col)

                    current_meta = {
                        **meta,
                        "target_column": t_col,
                        "target_column_index": t_col_idx,
                    }
                    yield (X.clone(), y), current_meta
            except Exception as e:
                t_col = t_col if "t_col" in locals() else "unknown"
                logger.error(
                    f"Error processing target '{t_col}' for group {grp_key_val}: {e}",
                    exc_info=True,
                )
                raise ScopeError(
                    f"Task '{task.name}', {self.scope_name}: Error for target or predictors in group {grp_key_val}: {e}"
                ) from e
