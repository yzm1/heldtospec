# src/heldtospec/scopes/strategies/base.py
import re
from abc import ABC, abstractmethod
from typing import Any, Iterator

import polars as pl
from pydantic import ValidationError as PydanticValidationError

from ...capabilities import ScopeCapability
from ...config import AnalysisTask, BaseScopeOptions
from ...errors import ConfigError
from ...log import logger


class Scope(ABC):
    """Abstract base class for all slicing strategies (Scopes)."""

    scope_name: str
    options_model: type[BaseScopeOptions]
    provides_capabilities: set[ScopeCapability]

    def _parse_and_validate_options_structure(
        self,
        strategy_options_dict: dict[str, Any],
        task_name_for_error: str,
        configured_scope: str | None = None,
    ) -> BaseScopeOptions:
        try:
            return self.options_model(**strategy_options_dict)
        except PydanticValidationError as e:
            # Name the scope the user actually wrote. Several scope names are
            # aliases, and the message reported only the canonical one:
            #
            #   scope: grouped                 -> "for 'per_group' scope"
            #   scope: slice_column_iterative  -> "for 'column_range' scope"
            #
            # so someone grepping their config for the name in the error found
            # nothing. The canonical name is still shown, because that is what
            # the documentation indexes on.
            scope_label = f"'{self.scope_name}'"
            if configured_scope and configured_scope != self.scope_name:
                scope_label = f"'{configured_scope}' (alias of '{self.scope_name}')"
            # `Details: {e}` interpolated the raw ValidationError, so a missing
            # option read as
            #
            #   Details: 2 validation errors for GroupedColumnIterativeScopeOptions
            #   group_by
            #     Field required [type=missing, input_value={}, input_type=dict]
            #
            # -- the model's internal class name and pydantic's type/input
            # triple, neither of which the reader can act on. Config errors
            # elsewhere are rendered as `key: reason`; this path is the same
            # kind of error and now reads the same way.
            problems = "; ".join(
                f"{'.'.join(str(part) for part in err['loc']) or '<root>'}: "
                f"{err['msg']}"
                for err in e.errors()
            )
            valid = ", ".join(sorted(self.options_model.model_fields))
            raise ConfigError(
                f"Invalid 'scope_options' for {scope_label} scope in task "
                f"'{task_name_for_error}': {problems}. "
                f"Valid options for this scope: {valid}."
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
            task_config.scope_options or {},
            task_config.name,
            configured_scope=task_config.scope,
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
        """Detect if a string is a regex pattern."""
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
        """Check if column name matches pattern (exact match or regex)."""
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
        """Apply include/exclude filters to column list."""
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
        """Resolve which columns to include in analysis."""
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

        try:
            start_idx = all_cols.index(start_col)
            end_idx = all_cols.index(end_col)
        except ValueError as e:  # Pragma: no cover
            # Should be caught by missing check above
            raise ConfigError(f"Task '{task_name}': Column index error: {e}") from e

        if start_idx > end_idx:
            logger.warning(
                f"Task '{task_name}', Scope '{self.scope_name}': Start '{start_col}' after end '{end_col}'. Slice empty."
            )
            return df.select([])

        cols_to_select = all_cols[start_idx : end_idx + 1]
        return df.select(cols_to_select)
