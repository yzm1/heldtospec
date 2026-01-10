# src/quivra/scopes/strategies/correlation.py
from typing import Any, Iterator

import polars as pl
from pydantic import AliasChoices, Field

from ...capabilities import ScopeCapability
from ...config import AnalysisTask, BaseScopeOptions
from ...errors import ConfigError, ScopeError
from ...log import logger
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
                f"Task '{task_name}', Scope '{self.scope_name}': Columns not found: {missing}"
            )

    def generate_slices(
        self, df: pl.LazyFrame, task: AnalysisTask, opts: BaseScopeOptions
    ) -> Iterator[tuple[pl.LazyFrame, dict[str, Any]]]:
        if not isinstance(opts, PredictorTargetCorrelationScopeOptions):
            raise ScopeError(
                "Internal: options type mismatch for PredictorTargetCorrelation."
            )

        logger.info(
            f"Task '{task.name}', {self.scope_name}: Preds={opts.predictor_cols}, "
            f"Targets={opts.target_cols}, Groups={opts.group_by}"
        )

        columns_to_select = opts.predictor_cols + opts.target_cols + opts.group_by

        # Apply column filters! (Optional, but consistent behavior)
        # However, correlation scope usually mandates specific columns.
        # If user explicitly filtered out a predictor in `exclude_columns`, we should respect it.
        # But `predictor_cols` are explicit. Let's assume explicit `predictor_cols` override generic exclusions?
        # OR: apply exclusion to the list of `predictor_cols`?

        # Current logic: Filters apply to the *passed* dataset.

        # Here we only check if filtering breaks things, or just remove filtered predictors.
        # Let's say we filter `predictor_cols` based on `exclude_columns`.

        filtered_predictors = self._apply_column_filters(
            opts.predictor_cols, opts.columns, opts.exclude_columns
        )
        filtered_targets = self._apply_column_filters(
            opts.target_cols, opts.columns, opts.exclude_columns
        )

        if len(filtered_predictors) < len(opts.predictor_cols):
            logger.warning(
                f"Task '{task.name}': Some predictor columns were filtered out."
            )
        if len(filtered_targets) < len(opts.target_cols):
            logger.warning(
                f"Task '{task.name}': Some target columns were filtered out."
            )

        if not filtered_predictors or not filtered_targets:
            logger.warning(
                f"Task '{task.name}': No predictors or targets remain after filtering. Empty slice."
            )
            yield df.select([]), {}
            return

        # Re-construct select list from filtered sets + grouping
        final_cols = list(set(filtered_predictors + filtered_targets + opts.group_by))

        slice_df = df.select(final_cols)

        # Naive implementation: Yield the whole slice (evaluator handles specifics?)
        # Or yield one slice per group?
        # The correlation metric usually handles internal grouping or expects specific format.
        # If group_by provided, we might want to yield per group like `per_group`.
        # However, `PredictorTargetCorrelationScope` likely delegates grouping to the metric logic
        # OR yields one big DF.

        # Looking at original code (which I need to verify below):
        yield (
            slice_df,
            {
                "scope": self.scope_name,
                "task_name": task.name,
                "predictors": filtered_predictors,
                "targets": filtered_targets,
                "groups": opts.group_by,
            },
        )
