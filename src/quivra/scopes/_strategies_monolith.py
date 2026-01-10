# src/quivra/scopes/strategies.py

import inspect
import logging
import re
import warnings
from abc import ABC, abstractmethod
from collections.abc import Iterator
from typing import Any, Optional, Set, Tuple, Type

import polars as pl
from pydantic import AliasChoices, Field, model_validator
from pydantic import ValidationError as PydanticValidationError

from ..capabilities import ScopeCapability
from ..config import AnalysisTask, BaseScopeOptions
from ..errors import ConfigError, ScopeError
from ..log import logger


# --- Strategy-Specific Option Models ---
class ColumnGlobalScopeOptions(BaseScopeOptions):
    pass


class EachRowScopeOptions(BaseScopeOptions):
    pass


class PartitionedScopeOptions(BaseScopeOptions):
    partition_by: str = Field(
        description="Column name to partition by.",
    )


class SampledScopeOptions(BaseScopeOptions):
    n: int | None = Field(default=None, description="Number of rows to sample.")
    fraction: float | None = Field(
        default=None, description="Fraction of rows to sample (0.0 to 1.0)."
    )
    seed: int | None = Field(
        default=None, description="Random seed for reproducibility."
    )
    with_replacement: bool = Field(
        default=False, description="Sample with replacement."
    )

    @model_validator(mode="after")
    def validate_sample_params(self) -> "SampledScopeOptions":
        if self.n is None and self.fraction is None:
            raise ValueError("Must specify either 'n' or 'fraction'.")
        if self.n is not None and self.fraction is not None:
            raise ValueError("Cannot specify both 'n' and 'fraction'.")
        return self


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


class GroupedColumnIterativeScopeOptions(BaseScopeOptions):
    group_by: str = Field(
        description="Column name to group by.",
        validation_alias=AliasChoices("group_by", "id_col"),
    )
    order_by: str = Field(
        description="Column name to order by within each group.",
        validation_alias=AliasChoices("order_by", "order_col"),
    )


class SliceColumnIterativeScopeOptions(BaseScopeOptions):
    column_range: str = Field(
        description="Column range (e.g., 'start_col,end_col') for the slice."
    )


class SliceAggregateScopeOptions(BaseScopeOptions):
    column_range: str | None = Field(
        default=None,
        description="Column range (e.g., 'start_col,end_col') for the aggregate slice. If None, uses all columns.",
    )


class PredictorTargetCorrelationScopeOptions(BaseScopeOptions):
    predictor_cols: list[str] = Field(min_length=1)
    target_cols: list[str] = Field(min_length=1)
    group_by: list[str] = Field(
        default_factory=list, validation_alias=AliasChoices("group_by", "group_by_cols")
    )


# --- Base Scope Class ---
class Scope(ABC):
    scope_name: str
    options_model: type[BaseScopeOptions]
    provides_capabilities: set[
        ScopeCapability
    ]  # Use set for Python 3.9+ hints, or typing.Set

    def _parse_and_validate_options_structure(
        self, strategy_options_dict: dict[str, Any], task_name_for_error: str
    ) -> BaseScopeOptions:
        try:
            return self.options_model(**strategy_options_dict)
        except PydanticValidationError as e:
            raise ConfigError(
                f"Invalid 'scope_options' for '{self.scope_name}' scope in task '{task_name_for_error}'. Details: {e}"
            ) from e

    @abstractmethod
    def validate_options_against_schema(
        self,
        parsed_options: BaseScopeOptions,
        available_columns: list[str],
        task_name: str,
    ) -> None:
        pass

    def get_validated_options(
        self, task_config: AnalysisTask, available_columns: list[str]
    ) -> BaseScopeOptions:
        parsed_opts = self._parse_and_validate_options_structure(
            task_config.scope_options or {}, task_config.name
        )
        self.validate_options_against_schema(
            parsed_opts, available_columns, task_config.name
        )
        return parsed_opts

    @abstractmethod
    def generate_slices(
        self,
        dataframe: pl.LazyFrame,
        task_config: AnalysisTask,
        validated_options: BaseScopeOptions,
    ) -> Iterator[tuple[Any, dict[str, Any]]]:
        pass

    def _is_regex_pattern(self, pattern: str) -> bool:
        """Detect if a string is a regex pattern.

        Args:
            pattern: String that may contain regex metacharacters

        Returns:
            True if pattern contains regex indicators, False otherwise
        """
        regex_indicators = [
            "^",
            "$",
            ".*",
            "[",
            "]",
            "(",
            ")",
            "|",
            "+",
            "?",
            "{",
            "}",
            "\\",
        ]
        return any(indicator in pattern for indicator in regex_indicators)

    def _matches_pattern(self, column_name: str, pattern: str) -> bool:
        """Check if column name matches pattern (exact match or regex).

        Args:
            column_name: Name of the column to check
            pattern: Pattern to match (exact string or regex)

        Returns:
            True if column matches pattern, False otherwise
        """
        if self._is_regex_pattern(pattern):
            try:
                return re.match(pattern, column_name) is not None
            except re.error as e:
                logger.warning(
                    f"Invalid regex pattern '{pattern}': {e}. Treating as non-match."
                )
                return False
        else:
            return column_name == pattern

    def _apply_column_filters(
        self,
        available_columns: list[str],
        columns: list[str] | None,
        exclude_columns: list[str] | None,
    ) -> list[str]:
        """Apply include/exclude filters to column list.

        Filter logic:
        1. Start with all available columns
        2. If 'columns' specified, keep only columns matching those patterns
        3. If 'exclude_columns' specified, remove columns matching those patterns

        Args:
            available_columns: All columns in the dataframe
            columns: Patterns to include (None means include all)
            exclude_columns: Patterns to exclude (None means exclude none)

        Returns:
            Filtered list of column names
        """
        result = list(available_columns)

        # Apply include filter
        if columns:
            result = [
                col
                for col in result
                if any(self._matches_pattern(col, pattern) for pattern in columns)
            ]
            logger.debug(
                f"After 'columns' filter: {len(result)} columns remain from {len(available_columns)}"
            )

        # Apply exclude filter
        if exclude_columns:
            original_count = len(result)
            result = [
                col
                for col in result
                if not any(
                    self._matches_pattern(col, pattern) for pattern in exclude_columns
                )
            ]
            logger.debug(
                f"After 'exclude_columns' filter: {len(result)} columns remain from {original_count}"
            )

        return result

    def resolve_columns(
        self,
        df: pl.LazyFrame,
        columns: list[str] | str | None,
        exclude_columns: list[str] | str | None,
        protected_columns: set[str] | None = None,
        column_subset: list[str] | None = None,
    ) -> list[str]:
        """Resolve which columns to include in analysis.

        Applies include/exclude filters while protecting structural columns
        (e.g., id_col, order_col) from being filtered out.

        Args:
            df: The LazyFrame to get columns from
            columns: Patterns to include (None = include all). Can be single string or list.
            exclude_columns: Patterns to exclude (None = exclude none). Can be single string or list.
            protected_columns: Columns that should never be filtered out (e.g., id_col).
                These columns will always be included in the result.
            column_subset: Pre-filtered subset to apply filters to (e.g., from column_range).
                If None, uses all columns from df.

        Returns:
            List of column names after applying filters. Protected columns appear first,
            followed by filtered columns.
        """
        protected = protected_columns or set()

        # Normalize columns/exclude_columns to lists (handle str | list[str] | None)
        cols = [columns] if isinstance(columns, str) else columns
        excl_cols = (
            [exclude_columns] if isinstance(exclude_columns, str) else exclude_columns
        )

        # Get initial column list
        if column_subset is not None:
            available = column_subset
        else:
            available = df.collect_schema().names()

        # Separate protected from filterable
        filterable = [col for col in available if col not in protected]

        # Apply filters to filterable columns only
        filtered = self._apply_column_filters(filterable, cols, excl_cols)

        # Return protected + filtered
        return sorted(list(protected)) + filtered

    def _get_column_range_slice(
        self, df: pl.LazyFrame, column_range_str: str, task_name: str
    ) -> pl.LazyFrame:
        logger.debug(
            f"Task '{task_name}', Scope '{self.scope_name}': Slicing by range '{column_range_str}'"
        )
        try:
            start_col, end_col = (s.strip() for s in column_range_str.split(",", 1))
            if not start_col or not end_col:
                raise ValueError("Start/end column names empty.")
        except ValueError as e:
            raise ConfigError(
                f"Task '{task_name}': Invalid column_range '{column_range_str}'. Error: {e}"
            ) from e

        all_cols = df.collect_schema().names()
        if not all_cols:
            logger.warning(
                f"Task '{task_name}', Scope '{self.scope_name}': DataFrame has no columns."
            )
            return df.select([])

        missing = [c for c in (start_col, end_col) if c not in all_cols]
        if missing:
            raise ConfigError(
                f"Task '{task_name}', Scope '{self.scope_name}': Columns not found: {missing}"
            )

        s_idx, e_idx = all_cols.index(start_col), all_cols.index(end_col)
        if s_idx > e_idx:
            logger.warning(
                f"Task '{task_name}', Scope '{self.scope_name}': Start '{start_col}' after end '{end_col}'. Slice empty."
            )
            return df.select([])
        return df.select(all_cols[s_idx : e_idx + 1])


# --- Registry ---
_SCOPE_REGISTRY: dict[str, type[Scope]] = {}


def register_scope(name: str):
    """Decorator to register a Scope strategy class.

    Args:
        name: Unique name for the scope strategy.

    Example:
        @register_scope("my_custom_scope")
        class MyScope(Scope):
            ...
    """

    def decorator(cls: type[Scope]):
        _SCOPE_REGISTRY[name] = cls
        # Ensure the class knows its own name if not already set (or override it)
        if not hasattr(cls, "scope_name") or cls.scope_name != name:
            cls.scope_name = name
        return cls

    return decorator


# --- Concrete Strategy Implementations ---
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


@register_scope("each_row")
class EachRowScope(Scope):
    scope_name = "each_row"
    options_model = EachRowScopeOptions
    provides_capabilities: set[ScopeCapability] = {
        ScopeCapability.PROVIDES_FULL_DATASOURCE,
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
        df_filtered = df.select(final_columns)

        try:
            # Collect and sort unique group keys first
            group_keys_df = (
                df_filtered.select(opts.group_by).unique().sort(opts.group_by).collect()
            )
            if group_keys_df.is_empty():
                logger.warning(
                    f"Task '{task.name}', {self.scope_name}: No unique group keys found for '{opts.group_by}'. No slices generated."
                )
                return

            group_keys = group_keys_df[opts.group_by].to_list()

            for grp_id_val in group_keys:  # Iterate over sorted keys
                if logger.isEnabledFor(logging.DEBUG):
                    logger.debug("Processing group key: %s", grp_id_val)
                grp_df = df_filtered.filter(pl.col(opts.group_by) == grp_id_val)
                meta = {
                    "scope": self.scope_name,
                    "task_name": task.name,
                    opts.group_by: grp_id_val,
                    "columns_after_filter": len(final_columns),
                }
                yield grp_df.sort(opts.order_by), meta
        except Exception as e:
            logger.error(f"Error during grouped iteration: {e}", exc_info=True)
            raise ScopeError(
                f"Task '{task.name}', {self.scope_name}: Error processing groups: {e}"
            ) from e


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
                    filter_expr &= pl.col(key_col) == current_group_keys[i]

                grp_df = df.filter(filter_expr)
                meta.update(dict(zip(opts.group_by, current_group_keys, strict=False)))

            try:
                X = grp_df.select(opts.predictor_cols)
                for t_col_idx, t_col in enumerate(opts.target_cols):
                    y = grp_df.select(t_col).collect().to_series()
                    current_meta = {
                        **meta,
                        "target_column": t_col,
                        "target_column_index": t_col_idx,
                    }
                    yield (X.clone(), y), current_meta
            except Exception as e:
                logger.error(
                    f"Error processing target '{t_col}' for group {grp_key_val}: {e}",
                    exc_info=True,
                )
                raise ScopeError(
                    f"Task '{task.name}', {self.scope_name}: Error for target '{t_col}' in group {grp_key_val}: {e}"
                ) from e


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
            partition_keys_df = (
                df_filtered.select(opts.partition_by)
                .unique()
                .sort(opts.partition_by)
                .collect()
            )

            if partition_keys_df.is_empty():
                logger.warning(
                    f"Task '{task.name}', {self.scope_name}: No unique keys found for '{opts.partition_by}'. No slices generated."
                )
                return

            partition_keys = partition_keys_df[opts.partition_by].to_list()

            for p_val in partition_keys:
                if logger.isEnabledFor(logging.DEBUG):
                    logger.debug("Processing partition: %s", p_val)
                p_df = df_filtered.filter(pl.col(opts.partition_by) == p_val)
                meta = {
                    "scope": self.scope_name,
                    "task_name": task.name,
                    opts.partition_by: p_val,
                    "partition_value": p_val,
                }
                yield p_df, meta

        except Exception as e:
            logger.error(f"Error during partitioned iteration: {e}", exc_info=True)
            raise ScopeError(
                f"Task '{task.name}', {self.scope_name}: Error processing partitions: {e}"
            ) from e


@register_scope("sampled")
class SampledScope(Scope):
    scope_name = "sampled"
    options_model = SampledScopeOptions
    provides_capabilities: set[ScopeCapability] = {
        ScopeCapability.PROVIDES_FULL_DATASOURCE,
    }

    def validate_options_against_schema(
        self,
        parsed_options: BaseScopeOptions,
        available_columns: list[str],
        task_name: str,
    ) -> None:
        # Options validation is handled by Pydantic model validator
        pass

    def generate_slices(
        self, df: pl.LazyFrame, task: AnalysisTask, opts: BaseScopeOptions
    ) -> Iterator[tuple[pl.LazyFrame, dict[str, Any]]]:
        if not isinstance(opts, SampledScopeOptions):
            raise ScopeError("Internal: options type mismatch for SampledScope.")

        logger.info(
            f"Task '{task.name}', {self.scope_name}: Sampling (n={opts.n}, fraction={opts.fraction}, seed={opts.seed})."
        )

        # Apply column filters if any
        final_columns = self.resolve_columns(df, opts.columns, opts.exclude_columns)
        df_filtered = df.select(final_columns)

        try:
            # LazyFrame does not support sample() directly.
            # We must collect, sample, and convert back to lazy.
            # Warning: This materializes the dataset in memory.
            df_collected = df_filtered.collect()

            sampled_df_eager = df_collected.sample(
                n=opts.n,
                fraction=opts.fraction,
                with_replacement=opts.with_replacement,
                seed=opts.seed,
            )

            sampled_df = sampled_df_eager.lazy()

            meta = {
                "scope": self.scope_name,
                "task_name": task.name,
                "sample_n": opts.n,
                "sample_fraction": opts.fraction,
                "sample_seed": opts.seed,
            }
            yield sampled_df, meta

        except Exception as e:
            logger.error(f"Error during sampling: {e}", exc_info=True)
            raise ScopeError(
                f"Task '{task.name}', {self.scope_name}: Error during sampling: {e}"
            ) from e


ALL_SCOPES = _SCOPE_REGISTRY

# Add aliases for backward compatibility
_ALIASES = {
    "column_global": "each_column",
    "grouped_column_iterative": "per_group",
    "slice_aggregate": "table",
    "slice_column_iterative": "column_range",
    "predictor_target_correlation": "correlation",
    # Also older aliases
    "columns": "each_column",
    "grouped": "per_group",
    "aggregate": "table",
}


def get_scope(scope_name: str) -> Scope:
    # Check aliases first (though we will register them in ALL_SCOPES later)
    # But since ALL_SCOPES reflects _SCOPE_REGISTRY, and we update it at the end
    # of the module, we should rely on that or look up recursively.

    # Simple lookup
    s_class = _SCOPE_REGISTRY.get(scope_name)
    if not s_class:
        # Check aliases explicitly if not yet registered (during import time edge cases)
        if scope_name in _ALIASES:
            return get_scope(_ALIASES[scope_name])

        available = list(_SCOPE_REGISTRY.keys())
        raise ConfigError(
            f"Unknown scope name: '{scope_name}' (Available: {sorted(set(available))})"
        )
    return s_class()


@register_scope("windowed")
class WindowedScope(Scope):
    scope_name = "windowed"
    options_model = WindowedScopeOptions
    provides_capabilities: set[ScopeCapability] = {
        ScopeCapability.PROVIDES_FULL_DATASOURCE,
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

        # 1. Get min/max timestamp
        try:
            # We need to cast to datetime if it's not?
            # Assuming it is temporal or compatible.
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

            for w in windows:
                start = w["window_start"]
                end = w["window_end"]

                # Filter [start, end)
                slice_df = df.filter((pl.col(ts_col) >= start) & (pl.col(ts_col) < end))

                # Apply column selection
                final_columns = self.resolve_columns(
                    df, opts.columns, opts.exclude_columns
                )
                slice_df = slice_df.select(final_columns)

                meta = {
                    "view_strategy": self.scope_name,
                    "task_name": task.name,
                    "window_start": start,
                    "window_end": end,
                }

                yield slice_df, meta

        except Exception as e:
            logger.error(f"Error generating windows: {e}", exc_info=True)
            raise ScopeError(f"Error generating windows: {e}") from e

# Apply aliases to registry at the end of module definition
for alias, target in _ALIASES.items():
    if target in _SCOPE_REGISTRY and alias not in _SCOPE_REGISTRY:
        _SCOPE_REGISTRY[alias] = _SCOPE_REGISTRY[target]
