import re
from collections.abc import Iterator
from typing import Any, overload

import polars as pl

from ..errors import ConfigError, ScopeError
from ..log import logger

#: Keys the results frame owns. `output/processing.py` builds its columns from
#: these, so a slice must not redefine them.
RESERVED_SLICE_META = frozenset(
    {"scope", "task_name", "column", "metric", "value", "details", "duration_ms"}
)


def add_slice_key(
    meta: dict[str, Any], key: str, value: Any, *, scope_name: str, task_name: str
) -> dict[str, Any]:
    """Record a scope's grouping column in the slice metadata, safely.

    `grouped.py` and `partitioned.py` each wrote `opts.group_by: g_val` into the
    metadata dict *after* the fixed keys, so a data source with a column named
    after one of them silently overwrote it. Grouping a real config by a column
    called `scope`:

        task  metric                  column  value  scope  group_value
        t     column_null_percentage  amount  0.0    A      A
        t     column_null_percentage  amount  0.0    B      B

    - the `scope` column of the results frame holds the group value instead of
    `per_group`. That column is part of the documented results contract and is
    read by the output plugins and by the history store
    (`attributes={"scope": record.get("scope") or "global"}`), so the corruption
    travels.
    """
    if key in RESERVED_SLICE_META or key in meta:
        logger.warning(
            "Task '%s', %s: the grouping column '%s' collides with a reserved "
            "slice metadata key, so it is not added to the slice metadata. The "
            "grouping still works; only the extra copy of the key is dropped.",
            task_name,
            scope_name,
            key,
        )
        return meta
    meta[key] = value
    return meta


@overload
def maybe_rechunk(df: pl.DataFrame) -> pl.DataFrame: ...


@overload
def maybe_rechunk(df: pl.LazyFrame) -> pl.LazyFrame: ...


def maybe_rechunk(df: pl.DataFrame | pl.LazyFrame) -> pl.DataFrame | pl.LazyFrame:
    """Rechunk only when a concrete DataFrame is available."""
    if isinstance(df, pl.DataFrame):
        return df.rechunk()
    return df


def _range(df: pl.LazyFrame, column_range_str: str) -> pl.LazyFrame:
    """Selects a contiguous range of columns based on names."""
    logger.debug("Horizontal view: Slicing columns by range '%s'", column_range_str)
    try:
        start_col, end_col = (s.strip() for s in column_range_str.split(",", 1))
        if not start_col or not end_col:
            raise ValueError("Start/end columns cannot be empty.")
    except ValueError as e:
        raise ConfigError(
            f"Invalid column_range format: '{column_range_str}'. Must be 'start_col,end_col'. Error: {e}"
        ) from e

    all_cols = df.collect_schema().names()
    if not all_cols:
        logger.warning(
            "Horizontal view: DataFrame has no columns for range '%s'.",
            column_range_str,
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
            "Horizontal view: Start '%s' after end '%s'. Slice empty.",
            start_col,
            end_col,
        )
        return df.select([])

    selected_cols = all_cols[s_idx : e_idx + 1]
    logger.debug(
        "Horizontal view: Selected cols for '%s': %s", column_range_str, selected_cols
    )
    return df.select(selected_cols)


def vertical_iter(
    df: pl.LazyFrame, id_col: str, order_col: str
) -> Iterator[tuple[pl.LazyFrame, dict[str, Any]]]:
    """Yields sorted groups based on id_col and order_col."""
    logger.info(
        "Generating 'vertical-iter' scope by id='%s', order='%s'", id_col, order_col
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
        # Get unique IDs to iterate over
        # We must collect to iterate, but we keep the yielded frames lazy
        unique_ids = df.select(id_col).unique().collect()

        # Sort IDs for consistent iteration order
        unique_ids = unique_ids.sort(id_col)

        for row in unique_ids.iter_rows(named=True):
            key = row[id_col]
            logger.debug("vertical-iter: Processing group ID '%s'", key)

            # Filter for this group
            # `== None` produces a null predicate in Polars, so a real null
            # group was previously emitted as an empty slice. `eq_missing`
            # gives grouping semantics: null is equal to null.
            group_df = df.filter(pl.col(id_col).eq_missing(key))

            # Optimize memory layout after filtering
            group_df = maybe_rechunk(group_df)

            yield group_df.sort(order_col), {"id": key, "column_list": schema_cols}
    except Exception as e:
        raise ScopeError(f"Error in 'vertical-iter': {e}") from e


def vertical_multi(df: pl.LazyFrame) -> Iterator[tuple[pl.LazyFrame, dict[str, Any]]]:
    """Yields the entire DataFrame once."""
    logger.info("Generating 'vertical-multi' scope (full DataFrame)")
    yield df, {}


def horizontal(
    df: pl.LazyFrame, column_range: str
) -> Iterator[tuple[pl.LazyFrame, dict[str, Any]]]:
    """Yields a DataFrame containing only the specified column range."""
    logger.info("Generating 'horizontal' scope with range='%s'", column_range)
    try:
        yield _range(df, column_range), {}
    except ConfigError:
        raise
    except Exception as e:
        raise ScopeError(f"Error in 'horizontal' scope: {e}") from e


def horizontal_slice_aggregate(
    df: pl.LazyFrame, column_range: str
) -> Iterator[tuple[pl.LazyFrame, dict[str, Any]]]:
    """Yields a DataFrame containing only the specified column range, for aggregate metrics."""
    logger.info(
        "Generating 'horizontal_slice_aggregate' scope with range='%s'", column_range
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
        raise ScopeError(f"Error in 'horizontal_slice_aggregate' scope: {e}") from e


def impact(
    df: pl.LazyFrame,
    predictors: list[str],
    targets: list[str],
    group_by: list[str],
) -> Iterator[tuple[tuple[pl.LazyFrame, pl.Series], dict[str, Any]]]:
    """Yields (X_lazy, y_series) tuples for each target, potentially grouped."""
    logger.info(
        "Generating 'impact' scope: preds=%s, targets=%s, groups=%s",
        predictors,
        targets,
        group_by,
    )
    schema_cols = df.collect_schema().names()
    missing = [c for c in predictors + targets + group_by if c not in schema_cols]
    if missing:
        raise ConfigError(
            f"impact view: Missing columns: {missing}. Cols: {schema_cols}"
        )

    try:
        if not group_by:
            # No grouping: single group with empty meta
            groups_to_process: list[tuple[dict[str, Any], pl.LazyFrame]] = [({}, df)]
        else:
            # Get unique group combinations
            unique_groups = df.select(group_by).unique().collect()
            # Sort for determinism
            unique_groups = unique_groups.sort(group_by)

            groups_to_process = []
            for row in unique_groups.iter_rows(named=True):
                # Build filter
                expr = pl.lit(True)
                for col, val in row.items():
                    expr &= pl.col(col).eq_missing(val)

                group_df = df.filter(expr)
                # Optimize memory layout after filtering
                group_df = maybe_rechunk(group_df)
                groups_to_process.append((row, group_df))

        for meta, group_df in groups_to_process:
            group_log = "all_data"
            if group_by:
                group_log = ", ".join(f"{k}={v}" for k, v in meta.items())

            logger.debug("impact: Processing group '%s'", group_log)

            X = group_df.select(predictors)
            for t_col in targets:
                if t_col in predictors:
                    logger.warning(
                        "impact: Target '%s' also in predictors for group '%s'.",
                        t_col,
                        group_log,
                    )
                y = group_df.select(t_col).collect().to_series()
                current_meta = {**meta, "target": t_col}
                logger.debug(
                    "impact: Yielding X(%s), y(%s, len:%d) for meta: %s",
                    X.collect_schema().names(),
                    t_col,
                    len(y),
                    current_meta,
                )
                yield (X.clone(), y.clone()), current_meta
    except Exception as e:
        target_log = t_col if "t_col" in locals() else "unknown"
        group_log = group_log if "group_log" in locals() else "unknown"
        raise ScopeError(
            f"Error in impact view group '{group_log}', target '{target_log}': {e}"
        ) from e
