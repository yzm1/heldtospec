# src/heldtospec/scopes/strategies/slice.py
from typing import Any, Iterator

import polars as pl
from pydantic import Field, field_validator

from ...capabilities import ScopeCapability
from ...config import AnalysisTask, BaseScopeOptions
from ...errors import ConfigError
from ...log import logger
from .base import Scope
from .registry import register_scope


def _validated_column_range(value: str | None) -> str | None:
    """Reject a range that names one column instead of two.

    `column_range: amount` passed `--validate-config` with exit 0 and failed
    the run with exit 4 and two tracebacks, the message carrying the Python
    cause -- "not enough values to unpack (expected 2, got 1)". The format is
    checked here so both paths refuse it the same way, at the same time, and
    say what was expected.
    """
    if value is None:
        return value
    parts = [part.strip() for part in value.split(",")]
    if len(parts) != 2 or not all(parts):
        raise ValueError(
            f"column_range must name exactly two columns as 'start,end'; got {value!r}"
        )
    return value


class SliceColumnIterativeScopeOptions(BaseScopeOptions):
    column_range: str = Field(
        description="Column range (e.g., 'start_col,end_col') for the slice."
    )

    _check_range = field_validator("column_range")(_validated_column_range)


class SliceAggregateScopeOptions(BaseScopeOptions):
    column_range: str | None = Field(
        default=None,
        description="Column range (e.g., 'start_col,end_col') for the aggregate slice. If None, uses all columns.",
    )

    _check_range = field_validator("column_range")(_validated_column_range)


class BaseRangeSliceScope(Scope):
    """Base class for strategies that slice by column range."""

    def _validate_range_columns(
        self, opts: BaseScopeOptions, available_columns: list[str], task_name: str
    ) -> None:
        """Check that a `column_range` names columns the source actually has.

        `_validated_column_range` already rejects the wrong *shape* -- the
        comment there records `column_range: amount` passing
        `--validate-config` with exit 0 and failing the run. The names went
        unchecked for the same reason one step later: they were only looked at
        during slice generation, so `column_range: "nope,also_nope"` planned
        cleanly and failed with exit 4.

        This is the method that exists for exactly this question, and the
        subclasses were implementing it as a type check with
        `_available_columns` deliberately unused.
        """
        column_range = getattr(opts, "column_range", None)
        if not column_range or not available_columns:
            return

        named = [part.strip() for part in column_range.split(",", 1)]
        missing = [name for name in named if name and name not in available_columns]
        if missing:
            raise ConfigError(
                f"Task '{task_name}', scope '{self.scope_name}': column_range "
                f"names {missing} which the source does not have. "
                f"Available: {available_columns}"
            )

    def generate_slices(
        self, df: pl.LazyFrame, task: AnalysisTask, opts: BaseScopeOptions
    ) -> Iterator[tuple[pl.LazyFrame, dict[str, Any]]]:
        # Ensure opts has the required attribute (duck typing or explicit check)
        # We check opts.column_range existence usually by type, but BaseScopeOptions doesn't have it.
        # So check getattr.
        column_range_str = getattr(opts, "column_range", None)

        # `column_range` is required on the iterative options model and
        # optional on the aggregate one, so pydantic has already enforced the
        # difference by the time we get here. (An `if ...: pass` used to stand
        # here saying as much.)

        if column_range_str:
            logger.info(
                "Task '%s', %s: Using range '%s'.",
                task.name,
                self.scope_name,
                column_range_str,
            )
            # First, get the column range slice
            slice_df = self._get_column_range_slice(df, column_range_str, task.name)
        else:
            logger.debug(
                "Task '%s', %s: No range specified, using all columns.",
                task.name,
                self.scope_name,
            )
            slice_df = df

        # Then apply column filters using helper
        columns_in_range = slice_df.collect_schema().names()
        filtered_columns = self.resolve_columns(
            slice_df,
            opts.columns,
            opts.exclude_columns,
            column_subset=columns_in_range,
        )

        if not filtered_columns:
            logger.warning(
                "Task '%s', Scope '%s': Column filters resulted in no columns. No metrics will be computed.",
                task.name,
                self.scope_name,
            )
            # Yield empty dataframe
            slice_df = slice_df.select([])
        elif len(filtered_columns) < len(columns_in_range):
            # Some columns were filtered out, select only remaining ones
            slice_df = slice_df.select(filtered_columns)
            logger.debug(
                "Task '%s': Filtered from %d to %d columns",
                task.name,
                len(columns_in_range),
                len(filtered_columns),
            )

        meta = {
            "scope": self.scope_name,
            "task_name": task.name,
            "column_range_applied": column_range_str,
        }

        # Differentiate behavior based on class/options type
        if isinstance(opts, SliceColumnIterativeScopeOptions):
            # Iterative behavior: Yield one slice per column
            for col in filtered_columns:
                col_df = slice_df.select(col)
                # Ensure we update meta to reflect the specific column being iterated
                col_meta = meta.copy()
                col_meta["column"] = col
                yield col_df, col_meta
        else:
            # Aggregate behavior: Yield the whole filtered slice once
            yield slice_df, meta


@register_scope("column_range")
class SliceColumnIterativeScope(BaseRangeSliceScope):
    scope_name = "column_range"
    options_model = SliceColumnIterativeScopeOptions
    provides_capabilities: set[ScopeCapability] = {
        ScopeCapability.ACCEPTS_COLUMN_RANGE_SLICING,
        # This was commented out as "Removed based on test expectation (yields 1
        # slice)", but the scope yields one slice *per column* - running it over
        # a three-column frame gives three slices of one column each - and no
        # test asserts otherwise. Declaring what it does:
        ScopeCapability.ITERATES_OVER_COLUMNS,
    }

    def validate_options_against_schema(
        self, opts: BaseScopeOptions, available_columns: list[str], task_name: str
    ) -> None:
        if not isinstance(opts, SliceColumnIterativeScopeOptions):
            raise TypeError(
                "Internal error: incorrect options type for SliceColumnIterative."
            )
        self._validate_range_columns(opts, available_columns, task_name)


@register_scope("table")
class SliceAggregateScope(BaseRangeSliceScope):
    scope_name = "table"
    options_model = SliceAggregateScopeOptions
    provides_capabilities: set[ScopeCapability] = {
        ScopeCapability.ACCEPTS_COLUMN_RANGE_SLICING,
        ScopeCapability.PROVIDES_AGGREGATE_SLICE,
    }

    def validate_options_against_schema(
        self, opts: BaseScopeOptions, available_columns: list[str], task_name: str
    ) -> None:
        if not isinstance(opts, SliceAggregateScopeOptions):
            raise TypeError(
                "Internal error: incorrect options type for SliceAggregate."
            )
        self._validate_range_columns(opts, available_columns, task_name)
