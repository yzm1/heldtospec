# --- src/metrics/stability_checks.py ---
from typing import (  # Set is from typing for Python 3.8, use `set` for 3.9+ hints
    Any,
    Optional,
    Set,
)

import polars as pl

from quivra.capabilities import (
    ViewCapability,  # Assuming quivra is in PYTHONPATH or installed
)
from quivra.errors import MetricError
from quivra.log import logger
from quivra.registry import register


@register
class CrossRunOutputStability:
    name = "cross_run_output_stability"
    requires_capabilities: set[
        ViewCapability
    ] = {  # Use typing.Set for broader compatibility or set for Py 3.9+
        ViewCapability.ACCEPTS_DATASOURCE_GROUPING,
        ViewCapability.ACCEPTS_DATASOURCE_ORDERING,
        ViewCapability.ITERATES_OVER_COLUMNS,
    }

    def __call__(self, df: pl.LazyFrame) -> dict[str, Any] | None:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return {
                "stddev": None,
                "range": None,
                "drift": None,
                "count": 0,
                "error": "No columns in slice",
            }
        col_name = col_names[0]

        try:
            # Check if the column is numeric or temporal, as these can be used for range/drift
            col_schema_type = schema[col_name]
            if not (col_schema_type.is_numeric() or col_schema_type.is_temporal()):
                logger.warning(
                    f"Metric '{self.name}': Column '{col_name}' (type: {col_schema_type}) is not numeric or temporal."
                )
                return {
                    "stddev": None,
                    "range": None,
                    "drift": None,
                    "count": 0,
                    "error": f"Column '{col_name}' not numeric/temporal",
                }

            # For stddev, we strictly need numeric data castable to float.
            float_series_for_stddev: pl.Series | None = None
            if col_schema_type.is_numeric():  # Only attempt cast if original is numeric
                try:
                    float_series_for_stddev = (
                        df.select(pl.col(col_name).cast(pl.Float64, strict=False))
                        .collect()
                        .to_series()
                        .drop_nulls()
                    )
                except pl.PolarsError:  # If cast fails even from numeric (e.g. large ints not fitting float64 exactly as expected by user)
                    logger.warning(
                        f"Metric '{self.name}': Column '{col_name}' (numeric) failed to cast to Float64 for stddev. Stddev will be None."
                    )
                    float_series_for_stddev = None  # Ensure it's None

            # For range/drift, collect the original series to handle dates/durations appropriately.
            original_series_for_range_drift = (
                df.select(pl.col(col_name)).collect().to_series().drop_nulls()
            )

            count_for_range_drift = len(original_series_for_range_drift)

            if count_for_range_drift == 0:
                return {
                    "stddev": None,
                    "range": None,
                    "drift": None,
                    "count": 0,
                    "error": "No non-null values",
                }

            std_dev: float | None = None
            if float_series_for_stddev is not None:
                count_std = len(float_series_for_stddev)
                if count_std >= 2:
                    std_dev = (
                        float_series_for_stddev.std()
                    )  # This will be float or None
                elif count_std == 1:
                    std_dev = 0.0

            val_range: float | None = None
            drift: float | None = None

            if count_for_range_drift >= 1:
                max_val = original_series_for_range_drift.max()
                min_val = original_series_for_range_drift.min()

                if max_val is not None and min_val is not None:
                    try:
                        diff_val = (
                            max_val - min_val
                        )  # Works for numeric, date, datetime, duration
                        if isinstance(
                            diff_val, (int, float)
                        ):  # Ruff UP038: isinstance(diff_val, int | float)
                            val_range = float(diff_val)
                        elif hasattr(
                            diff_val, "total_seconds"
                        ):  # For timedelta/Duration
                            val_range = diff_val.total_seconds()
                    except TypeError:
                        val_range = None

            if count_for_range_drift >= 2:
                last_val = original_series_for_range_drift.item(-1)
                first_val = original_series_for_range_drift.item(0)
                if last_val is not None and first_val is not None:
                    try:
                        diff_val_drift = last_val - first_val
                        # abs() works for numbers and timedelta (Polars Duration)
                        abs_diff_val_drift = abs(diff_val_drift)
                        if isinstance(
                            abs_diff_val_drift, (int, float)
                        ):  # Ruff UP038: isinstance(abs_diff_val_drift, int | float)
                            drift = float(abs_diff_val_drift)
                        elif hasattr(abs_diff_val_drift, "total_seconds"):
                            drift = abs_diff_val_drift.total_seconds()
                    except TypeError:
                        drift = None
            elif count_for_range_drift == 1:  # Single non-null value
                val_range = 0.0
                drift = 0.0

            return {
                "stddev": std_dev,
                "range": val_range,
                "drift": drift,
                "count": count_for_range_drift,
            }

        except Exception as e:
            logger.error(
                f"Error calculating {self.name} for column '{col_name}': {e}",
                exc_info=True,
            )
            return {
                "stddev": None,
                "range": None,
                "drift": None,
                "count": 0,
                "error": f"Unexpected error: {e}",
            }


@register
class ValueAnomalyZScore:
    name = "value_anomaly_zscore"
    requires_capabilities: set[ViewCapability] = {
        ViewCapability.ACCEPTS_DATASOURCE_ORDERING,
        ViewCapability.ITERATES_OVER_COLUMNS,
    }

    def _parse_threshold(self, metric_instance_name: str) -> float:
        parts = metric_instance_name.split("_threshold_")
        if len(parts) > 1:
            try:
                return float(parts[-1].replace("p", "."))
            except ValueError:
                logger.warning(
                    f"Could not parse threshold from '{metric_instance_name}'. Defaulting to 2.0."
                )
        return 2.0

    def __call__(self, df: pl.LazyFrame) -> dict[str, Any] | None:
        metric_name_in_use = getattr(self, "name", ValueAnomalyZScore.name)
        threshold = self._parse_threshold(metric_name_in_use)
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return {
                "is_anomaly": None,
                "z_score": None,
                "value": None,
                "error": "No columns in slice",
                "threshold": threshold,
            }
        col_name = col_names[0]

        try:
            if not schema[col_name].is_numeric():
                return {
                    "is_anomaly": None,
                    "z_score": None,
                    "value": None,
                    "error": f"Column '{col_name}' not numeric",
                    "threshold": threshold,
                }

            try:
                # Explicitly cast to Float64 for all Z-score calculations
                numeric_series = (
                    df.select(pl.col(col_name).cast(pl.Float64, strict=False))
                    .collect()
                    .to_series()
                    .drop_nulls()
                )
            except pl.PolarsError as e:
                return {
                    "is_anomaly": None,
                    "z_score": None,
                    "value": None,
                    "error": f"Cast to numeric (Float64) failed: {e}",
                    "threshold": threshold,
                }

            count = len(numeric_series)
            if count == 0:
                return {
                    "is_anomaly": False,
                    "z_score": None,
                    "value": None,
                    "reason": "No non-null numeric values after casting",
                    "threshold": threshold,
                }

            last_value: float | None = numeric_series.item(-1) if count > 0 else None
            if count < 3:
                return {
                    "is_anomaly": False,
                    "z_score": None,
                    "value": last_value,
                    "reason": "Insufficient data for Z-score (less than 3 non-null values)",
                    "threshold": threshold,
                }

            mean_val: float | None = numeric_series.mean()  # Returns float or None
            std_val: float | None = numeric_series.std()  # Returns float or None

            is_anomaly: bool | None = False
            z_score: float | None = None
            reason_msg: str | None = None

            if std_val is None or mean_val is None or last_value is None:
                reason_msg = (
                    "Cannot calculate Z-score (mean, std, or last_value is None)"
                )
                is_anomaly = None
            elif std_val == 0:
                reason_msg = "Cannot calculate Z-score (std is zero, all values likely identical)"
                is_anomaly = False
                z_score = 0.0 if last_value == mean_val else float("inf")
            else:  # std_val, mean_val, last_value are all valid floats here
                z_score = abs(last_value - mean_val) / std_val
                is_anomaly = z_score > threshold

            result_dict = {
                "is_anomaly": is_anomaly,
                "z_score": z_score,
                "value": last_value,
                "threshold": threshold,
                "mean": mean_val,
                "stddev": std_val,
                "count": count,
            }
            if reason_msg:
                result_dict["reason"] = reason_msg
            return result_dict
        except Exception as e:
            logger.error(
                f"Error calculating {metric_name_in_use} for column '{col_name}': {e}",
                exc_info=True,
            )
            return {
                "is_anomaly": None,
                "z_score": None,
                "value": None,
                "error": str(e),
                "threshold": threshold,
            }
