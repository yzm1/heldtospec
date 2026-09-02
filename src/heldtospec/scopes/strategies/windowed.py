# src/heldtospec/scopes/strategies/windowed.py
from typing import Any, Iterator

import polars as pl
from pydantic import Field

from ...capabilities import ScopeCapability
from ...config import AnalysisTask, BaseScopeOptions
from ...errors import ConfigError, ScopeError
from ...log import logger
from ..helpers import maybe_rechunk
from .base import Scope
from .registry import register_scope


class WindowedScopeOptions(BaseScopeOptions):
    timestamp_col: str = Field(
        description="Column containing timestamps for windowing.",
    )
    window_size: str = Field(
        description="Size of the window (e.g., '1h', '1d').",
    )
    step: str | None = Field(
        default=None,
        description="Step size for sliding windows. If None, defaults to window_size (tumbling windows).",
    )


@register_scope("windowed")
class WindowedScope(Scope):
    scope_name = "windowed"
    options_model = WindowedScopeOptions
    provides_capabilities: set[ScopeCapability] = {
        ScopeCapability.PROVIDES_FULL_DATASOURCE,
        # `EVALUATION_HANDLERS` maps this scope to
        # `_evaluate_iterative_column_metrics` deliberately - its docstring
        # names `windowed` as "the notable case" where slicing shape does not
        # communicate evaluation semantics. Declaring the capability the
        # evaluator already exercises keeps plan-time validation in step with
        # it; without this, `planning.py` rejected `columns:` on a windowed task
        # as "column-specific metrics with aggregate scope", even though
        # relaxing that rule shows the pairing produces exactly the right
        # result - one row per window, per requested column.
        ScopeCapability.ITERATES_OVER_COLUMNS,
    }

    def validate_options_against_schema(
        self,
        parsed_options: BaseScopeOptions,
        available_columns: list[str],
        task_name: str,
    ) -> None:
        if not isinstance(parsed_options, WindowedScopeOptions):
            raise ScopeError("Internal: options type mismatch")

        if parsed_options.timestamp_col not in available_columns:
            raise ConfigError(
                f"Timestamp column '{parsed_options.timestamp_col}' not found in task '{task_name}'."
            )

    def generate_slices(
        self, df: pl.LazyFrame, task: AnalysisTask, opts: BaseScopeOptions
    ) -> Iterator[tuple[pl.LazyFrame, dict[str, Any]]]:
        if not isinstance(opts, WindowedScopeOptions):
            raise ScopeError("Internal: options type mismatch")

        ts_col = opts.timestamp_col
        timestamp_dtype = df.collect_schema()[ts_col]
        if timestamp_dtype != pl.Date and not isinstance(timestamp_dtype, pl.Datetime):
            raise ConfigError(
                f"Task '{task.name}', windowed: timestamp_col '{ts_col}' must "
                f"be Date or Datetime, got {timestamp_dtype}."
            )

        # 1. Get min/max timestamp
        try:
            bounds = df.select(
                pl.col(ts_col).min().alias("min"), pl.col(ts_col).max().alias("max")
            ).collect()

            min_ts = bounds.item(0, "min")
            max_ts = bounds.item(0, "max")

            if min_ts is None or max_ts is None:
                logger.warning(
                    f"Task '{task.name}': Timestamp column '{ts_col}' is all null or empty. No windows generated."
                )
                return

        except Exception as e:
            raise ScopeError(
                f"Error getting timestamp bounds for '{ts_col}': {e}"
            ) from e

        # 2. Generate windows
        step = opts.step if opts.step else opts.window_size

        try:
            # Use polars to generate range.
            # We create a dummy DataFrame to use the expression context.
            # We need to ensure min_ts and max_ts are valid for datetime_range.

            range_df = pl.DataFrame({"start": [min_ts]}).select(
                pl.datetime_range(
                    start=pl.lit(min_ts),
                    end=pl.lit(max_ts),
                    interval=step,
                    closed="both",
                    eager=True,
                ).alias("window_start")
            )

            # Calculate window ends
            windows_df = range_df.select(
                pl.col("window_start"),
                (pl.col("window_start").dt.offset_by(opts.window_size)).alias(
                    "window_end"
                ),
            )

            windows = windows_df.to_dicts()

            logger.info(
                f"Task '{task.name}': Generated {len(windows)} windows from {min_ts} to {max_ts} (size={opts.window_size}, step={step})."
            )

            # Resolved once: it depends only on the frame's schema and the
            # options, neither of which changes per window.
            final_columns = self.resolve_columns(df, opts.columns, opts.exclude_columns)

            for w in windows:
                start = w["window_start"]
                end = w["window_end"]

                # Filter [start, end)
                slice_df = df.filter((pl.col(ts_col) >= start) & (pl.col(ts_col) < end))
                # Optimize memory layout after filtering
                slice_df = maybe_rechunk(slice_df)

                slice_df = slice_df.select(final_columns)

                # Every other scope writes `scope`; this one alone wrote
                # `view_strategy`, the vocabulary of the pre-refactor "views"
                # design that also left `# --- src/heldtospec/views/helpers.py ---`
                # at the top of scopes/helpers.py. The results frame is built
                # from these keys, so a windowed run produced no `scope` column
                # at all:
                #
                #   task_name  metric  column  value  view_strategy  window_start
                #   t          column… amount  0.0    windowed       2024-01-01…
                #
                # `cli/runner.py` reads `record.get("scope") or "global"` when
                # writing history, so every windowed result was filed as
                # "global", and anything selecting the `scope` column raised.
                # Nothing reads `view_strategy`.
                meta = {
                    "scope": self.scope_name,
                    "task_name": task.name,
                    "window_start": start,
                    "window_end": end,
                }

                yield slice_df, meta

        except Exception as e:
            logger.error(f"Error generating windows: {e}", exc_info=True)
            raise ScopeError(f"Error generating windows: {e}") from e
