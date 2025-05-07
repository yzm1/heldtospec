# --- src/quivra/evaluator.py ---

import re
from typing import Any
from typing import Dict
from typing import List as TypingList

import polars as pl

from .config import ColumnMetricRule
from .config import Estimator
from .errors import MetricError  # Expect this specific error from wrapped metrics
from .log import logger
from .registry import metrics as get_metric_funcs  # Renamed import for clarity


def _metrics_for_col(
    col_name: str, rules: TypingList[ColumnMetricRule], default_metrics: TypingList[str]
) -> TypingList[str]:
    """Determines the list of metric names to apply to a given column based on rules."""
    for rule in rules:
        for pattern_str in rule.cols:
            is_match = False
            try:
                # Heuristic check for regex characters vs literal match
                if re.search(r"[.^$*+?{}\[\]\\|()]", pattern_str):
                    if re.fullmatch(pattern_str, col_name):
                        is_match = True
                elif pattern_str == col_name:
                    is_match = True
            except re.error as re_err:
                # Log error for invalid regex patterns in config and skip the pattern
                logger.error(
                    f"Invalid regex pattern '{pattern_str}' found in column_metrics rule. Skipping pattern. Error: {re_err}"
                )
                continue  # Move to the next pattern in the rule
            if is_match:
                return rule.metrics  # Return metrics from the first matching rule
    return default_metrics  # Return default if no rules matched


def run(df: pl.LazyFrame, est: Estimator, view_iter) -> TypingList[Dict[str, Any]]:
    """Runs an estimator by iterating through view slices and applying metrics."""
    results: TypingList[Dict[str, Any]] = []
    logger.info(
        f"Running estimator '{est.name}' (dataset: '{est.dataset}', view: '{est.view}')"
    )

    processed_slices_count = 0
    for data_slice, meta_info in view_iter:
        processed_slices_count += 1
        logger.debug(
            f"Estimator '{est.name}': Processing slice {processed_slices_count} with meta: {meta_info}"
        )

        # --- Check for and skip empty data slices ---
        is_slice_empty = False
        slice_schema = None
        try:
            if isinstance(data_slice, pl.LazyFrame):
                slice_schema = data_slice.collect_schema()  # Check schema safely
                is_slice_empty = (
                    not slice_schema or data_slice.limit(1).collect().is_empty()
                )
            elif isinstance(data_slice, tuple):  # Impact view: (X_lazy, y_series)
                x_schema = data_slice[0].collect_schema()
                is_slice_empty = (
                    not x_schema
                    or data_slice[0].limit(1).collect().is_empty()
                    or data_slice[1].is_empty()
                )
        except Exception as e:
            logger.warning(
                f"Estimator '{est.name}', meta: {meta_info}: Error checking if slice is empty: {e}. Assuming not empty."
            )
            is_slice_empty = False  # Proceed cautiously if check fails

        if is_slice_empty:
            logger.warning(
                f"Estimator '{est.name}', meta: {meta_info}: Skipping empty data slice."
            )
            continue
        # -------------------------------------------

        # --- Apply metrics based on view type ---
        if isinstance(data_slice, pl.LazyFrame):  # Vertical/Horizontal views
            slice_lf = data_slice
            current_cols = (
                slice_lf.collect_schema().names()
            )  # Use schema collected earlier if available

            for col_name in current_cols:
                metric_names = _metrics_for_col(
                    col_name, est.column_metrics, est.default_metrics
                )
                if not metric_names:
                    continue  # Skip if no metrics for this column

                for m_name in metric_names:
                    metric_result_value = f"ERROR: Metric '{m_name}' execution failed unexpectedly."  # Default error
                    try:
                        metric_fn = get_metric_funcs([m_name])[
                            0
                        ]  # Retrieve wrapped metric func
                        logger.debug(
                            f"Estimator '{est.name}': Apply metric '{m_name}' on col '{col_name}', meta: {meta_info}"
                        )
                        # Apply metric to a LazyFrame containing only the target column
                        metric_result_value = metric_fn(slice_lf.select(col_name))
                    except (
                        MetricError
                    ) as me:  # Catch specific error from registry wrapper
                        # Use the message from the MetricError (which includes original exception)
                        err_msg = me.args[0] if me.args else "Metric execution failed."
                        # Error already logged by registry wrapper, no need to log again here unless adding context
                        metric_result_value = f"ERROR: {err_msg}"
                    except (
                        Exception
                    ) as e:  # Catch unexpected errors *outside* the metric call itself
                        logger.error(
                            f"Unexpected error during metric application setup for '{m_name}' on '{col_name}': {e}",
                            exc_info=True,
                        )
                        metric_result_value = (
                            f"ERROR: Unexpected evaluator error - {type(e).__name__}"
                        )

                    # Append result record (value is either metric result or error string)
                    results.append(
                        {
                            **meta_info,
                            "column": col_name,
                            "metric": m_name,
                            "value": metric_result_value,
                        }
                    )

        else:  # Impact view: data_slice is (X_lazy, y_series)
            X_lazy, y_series = data_slice
            if not est.default_metrics:
                continue  # Skip if no default metrics defined

            for m_name in est.default_metrics:
                metric_result_value = (
                    f"ERROR: Metric '{m_name}' execution failed unexpectedly."
                )
                try:
                    metric_fn = get_metric_funcs([m_name])[0]
                    logger.debug(
                        f"Estimator '{est.name}': Apply impact metric '{m_name}', meta: {meta_info}"
                    )
                    metric_result_value = metric_fn(
                        X_lazy, y_series
                    )  # Pass both X and y
                except MetricError as me:
                    err_msg = me.args[0] if me.args else "Metric execution failed."
                    metric_result_value = f"ERROR: {err_msg}"
                except Exception as e:
                    logger.error(
                        f"Unexpected error during impact metric application setup for '{m_name}': {e}",
                        exc_info=True,
                    )
                    metric_result_value = (
                        f"ERROR: Unexpected evaluator error - {type(e).__name__}"
                    )

                results.append(
                    {**meta_info, "metric": m_name, "value": metric_result_value}
                )

    if processed_slices_count == 0:
        logger.warning(f"Estimator '{est.name}': View iterator yielded no data slices.")
    logger.info(
        f"Estimator '{est.name}' evaluation finished. Generated {len(results)} records."
    )
    return results
