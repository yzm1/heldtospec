# --- src/quivra/views.py ---

import re
from collections.abc import Iterator
from typing import Any, Dict, Tuple
from typing import List as TypingList

import polars as pl

from .errors import ConfigError, ViewError
from .log import logger


def _range(df: pl.LazyFrame, column_range_str: str) -> pl.LazyFrame:
    """Selects a contiguous range of columns based on names."""
    logger.debug(f"Horizontal view: Slicing columns by range '{column_range_str}'")
    try:
        start_col, end_col = [s.strip() for s in column_range_str.split(",", 1)]
        if not start_col or not end_col:
            raise ValueError("Start/end columns cannot be empty.")
    except ValueError as e:
        raise ConfigError(
            f"Invalid column_range format: '{column_range_str}'. Must be 'start_col,end_col'. Error: {e}"
        ) from e

    all_cols = df.collect_schema().names()
    if not all_cols:
        logger.warning(
            f"Horizontal view: DataFrame has no columns for range '{column_range_str}'."
        )
        return df.select([])

    if start_col not in all_cols:
        raise ConfigError(
            f"Start column '{start_col}' not found in DataFrame columns: {all_cols}"
        )
    if end_col not in all_cols:
        raise ConfigError(
            f"End column '{end_col}' not found in DataFrame columns: {all_cols}"
        )

    s_idx, e_idx = all_cols.index(start_col), all_cols.index(end_col)
    if s_idx > e_idx:
        logger.warning(
            f"Horizontal view: Start '{start_col}' after end '{end_col}'. Slice empty."
        )
        return df.select([])

    selected_cols = all_cols[s_idx : e_idx + 1]
    logger.debug(
        f"Horizontal view: Selected cols for '{column_range_str}': {selected_cols}"
    )
    return df.select(selected_cols)


def vertical_iter(
    df: pl.LazyFrame, id_col: str, order_col: str
) -> Iterator[tuple[pl.LazyFrame, dict[str, Any]]]:
    """Yields sorted groups based on id_col and order_col."""
    logger.info(
        f"Generating 'vertical-iter' view by id='{id_col}', order='{order_col}'"
    )
    schema_cols = df.collect_schema().names()
    if id_col not in schema_cols:
        raise ConfigError(
            f"vertical-iter: id_col '{id_col}' missing. Cols: {schema_cols}"
        )
    if order_col not in schema_cols:
        raise ConfigError(
            f"vertical-iter: order_col '{order_col}' missing. Cols: {schema_cols}"
        )
    try:
        # FIXED: Added type ignore for Pylance false positive
        for key, group_df in df.group_by(id_col, maintain_order=True):  # type: ignore
            logger.debug(f"vertical-iter: Processing group ID '{key}'")
            yield group_df.sort(order_col), {"id": key, "column_list": schema_cols}
    except Exception as e:
        raise ViewError(f"Error in 'vertical-iter': {e}") from e


def vertical_multi(df: pl.LazyFrame) -> Iterator[tuple[pl.LazyFrame, dict[str, Any]]]:
    """Yields the entire DataFrame once."""
    logger.info("Generating 'vertical-multi' view (full DataFrame)")
    yield df, {}


def horizontal(
    df: pl.LazyFrame, column_range: str
) -> Iterator[tuple[pl.LazyFrame, dict[str, Any]]]:
    """Yields a DataFrame containing only the specified column range."""
    logger.info(f"Generating 'horizontal' view with range='{column_range}'")
    try:
        yield _range(df, column_range), {}
    except ConfigError:
        raise
    except Exception as e:
        raise ViewError(f"Error in 'horizontal' view: {e}") from e


def horizontal_slice_aggregate(
    df: pl.LazyFrame, column_range: str
) -> Iterator[tuple[pl.LazyFrame, dict[str, Any]]]:
    """Yields a DataFrame containing only the specified column range, for aggregate metrics."""
    logger.info(
        f"Generating 'horizontal_slice_aggregate' view with range='{column_range}'"
    )
    try:
        # _range selects the columns for the horizontal slice
        yield (
            _range(df, column_range),
            {"column_range_applied": column_range},
        )  # meta_info can indicate the range
    except ConfigError:  # Propagate ConfigError from _range
        raise
    except Exception as e:
        raise ViewError(f"Error in 'horizontal_slice_aggregate' view: {e}") from e


def impact(
    df: pl.LazyFrame,
    predictors: list[str],
    targets: list[str],
    group_by: list[str],
) -> Iterator[tuple[tuple[pl.LazyFrame, pl.Series], dict[str, Any]]]:
    """Yields (X_lazy, y_series) tuples for each target, potentially grouped."""
    logger.info(
        f"Generating 'impact' view: preds={predictors}, targets={targets}, groups={group_by}"
    )
    schema_cols = df.collect_schema().names()
    missing = [c for c in predictors + targets + group_by if c not in schema_cols]
    if missing:
        raise ConfigError(
            f"impact view: Missing columns: {missing}. Cols: {schema_cols}"
        )

    groups_iter = (
        [("", df.clone())]
        if not group_by
        else df.group_by(group_by, maintain_order=True)
    )

    # FIXED: Added type ignore for Pylance false positive
    for group_key, group_df in groups_iter:  # type: ignore
        meta = {}
        group_log = "all_data"
        if group_by:
            keys = group_key if isinstance(group_key, tuple) else (group_key,)
            meta = dict(zip(group_by, keys, strict=False))
            group_log = ", ".join(f"{k}={v}" for k, v in meta.items())
        logger.debug(f"impact: Processing group '{group_log}'")
        try:
            X = group_df.select(predictors)
            for t_col in targets:
                if t_col in predictors:
                    logger.warning(
                        f"impact: Target '{t_col}' also in predictors for group '{group_log}'."
                    )
                y = group_df.select(t_col).collect().to_series()
                current_meta = {**meta, "target": t_col}
                logger.debug(
                    f"impact: Yielding X({X.columns}), y({t_col}, len:{len(y)}) for meta: {current_meta}"
                )
                yield (X.clone(), y.clone()), current_meta
        except Exception as e:
            target_log = t_col if "t_col" in locals() else "unknown"
            raise ViewError(
                f"Error in impact view group '{group_log}', target '{target_log}': {e}"
            ) from e
