# --- src/metrics/stability_checks.py ---
from typing import Any, Dict, Optional, Union

import polars as pl

from quivra.errors import MetricError
from quivra.log import logger  # Import logger here
from quivra.registry import register


@register
class CrossRunOutputStability:
    """Calculates stability stats (stddev, range, drift) for a value across runs.
    Expects input DataFrame slice from a 'vertical-iter' view,
    grouped by tech_id, ordered by run_id/timestamp, containing one column with the value to check.
    """

    name = "cross_run_output_stability"

    def __call__(self, df: pl.LazyFrame) -> Optional[Dict[str, Any]]:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return {"stddev": None, "range": None, "drift": None, "count": 0}
        col_name = col_names[0]

        try:
            if not schema[col_name].is_numeric():
                return {
                    "stddev": None,
                    "range": None,
                    "drift": None,
                    "count": 0,
                    "error": "Not numeric",
                }

            collected_series = (
                df.select(pl.col(col_name)).collect().to_series().drop_nulls()
            )
            count = len(collected_series)

            if count < 2:
                return {
                    "stddev": 0.0 if count == 1 else None,
                    "range": 0.0 if count == 1 else None,
                    "drift": 0.0 if count == 1 else None,
                    "count": count,
                }

            std_dev: Optional[float] = collected_series.std()
            max_val = collected_series.max()
            min_val = collected_series.min()
            val_range: Optional[float] = None
            # FIXED: Added checks for None and cast to float
            if max_val is not None and min_val is not None:
                try:
                    # Ensure subtraction is possible and cast result
                    val_range = float(max_val - min_val)
                except TypeError:
                    logger.warning(
                        f"Could not calculate range for {col_name} due to incompatible types for subtraction ({type(max_val)}, {type(min_val)})."
                    )
                    val_range = None

            # Drift: absolute difference between last and first value
            drift: Optional[float] = None
            if count >= 2:
                last_val = collected_series.item(-1)
                first_val = collected_series.item(0)
                if last_val is not None and first_val is not None:
                    try:
                        # Ensure subtraction is possible and cast result
                        drift = float(abs(last_val - first_val))
                    except TypeError:
                        logger.warning(
                            f"Could not calculate drift for {col_name} due to incompatible types for subtraction ({type(last_val)}, {type(first_val)})."
                        )
                        drift = 0.0  # Or None? Defaulting to 0 drift if types mismatch unexpectedly
                else:
                    drift = 0.0
            else:
                drift = 0.0

            return {
                "stddev": std_dev,
                "range": val_range,
                "drift": drift,
                "count": count,
            }
        except Exception as e:
            logger.error(f"Error calculating {self.name} for column '{col_name}': {e}")
            return {
                "stddev": None,
                "range": None,
                "drift": None,
                "count": 0,
                "error": str(e),
            }


@register
class ValueAnomalyZScore:
    """Detects if the LAST value in a series (e.g., last run) is an outlier (Z-score > threshold).
    Expects input similar to CrossRunOutputStability (numeric column, ordered by run).
    Requires parameter: threshold (e.g., value_anomaly_zscore_threshold_2_5 means Z > 2.5)
    """

    name = "value_anomaly_zscore"  # Base name

    def _parse_threshold(self, metric_instance_name: str) -> float:
        parts = metric_instance_name.split("_")
        try:
            if "threshold" in parts:
                idx = parts.index("threshold")
                if idx + 1 < len(parts):
                    threshold_str = parts[idx + 1].replace("p", ".")
                    return float(threshold_str)
            return 2.0
        except ValueError:
            return 2.0

    def __call__(self, df: pl.LazyFrame) -> Optional[Dict[str, Any]]:
        threshold = self._parse_threshold(
            getattr(self, "name", "value_anomaly_zscore_threshold_2p0")
        )

        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return {"is_anomaly": None, "z_score": None, "value": None}
        col_name = col_names[0]

        try:
            if not schema[col_name].is_numeric():
                return {
                    "is_anomaly": None,
                    "z_score": None,
                    "value": None,
                    "error": "Not numeric",
                }

            collected_series = (
                df.select(pl.col(col_name)).collect().to_series().drop_nulls()
            )
            count = len(collected_series)

            if count < 3:
                return {
                    "is_anomaly": False,
                    "z_score": None,
                    "value": collected_series.item(-1) if count > 0 else None,
                    "reason": "Insufficient data",
                }

            mean = collected_series.mean()
            std = collected_series.std()
            last_value = collected_series.item(-1)

            is_anomaly: Optional[bool] = False  # Default to False if calculation fails
            z_score: Optional[float] = None

            if std is None or std == 0 or mean is None or last_value is None:
                # Cannot calculate Z-score reliably
                z_score = None
                is_anomaly = False
            else:
                # All components are valid numbers
                try:
                    z_score = abs(last_value - mean) / std
                    # FIXED: Check z_score is not None before comparing
                    is_anomaly = z_score is not None and z_score > threshold
                except TypeError:
                    logger.warning(
                        f"Could not calculate Z-score for {col_name} due to TypeError during calculation."
                    )
                    z_score = None
                    is_anomaly = False

            return {
                "is_anomaly": is_anomaly,
                "z_score": z_score,
                "value": last_value,
                "threshold": threshold,
            }

        except Exception as e:
            logger.error(f"Error calculating {self.name} for column '{col_name}': {e}")
            return {"is_anomaly": None, "error": str(e)}
