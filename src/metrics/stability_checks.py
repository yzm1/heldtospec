# --- src/metrics/stability_checks.py ---
from typing import Any, Dict, Optional, Union  # Added Union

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

    # FIXED: Changed return type hint to accommodate mixed types (int, float, str, None)
    def __call__(self, df: pl.LazyFrame) -> Optional[Dict[str, Any]]:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            # Ensure return matches (or is compatible with) the hint
            return {"stddev": None, "range": None, "drift": None, "count": 0}
        col_name = col_names[0]

        try:
            if not schema[col_name].is_numeric():
                # Ensure return matches (or is compatible with) the hint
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
                # Return dictionary with types compatible with Any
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
            # FIXED: Added checks for None before subtraction to satisfy type checker
            if max_val is not None and min_val is not None:
                val_range = max_val - min_val

            # Drift: absolute difference between last and first value
            drift: Optional[float] = None
            if count >= 2:
                # Explicitly handle potential None from indexing empty/short series (though count>=2 check helps)
                last_val = collected_series.item(-1)
                first_val = collected_series.item(0)
                if last_val is not None and first_val is not None:
                    drift = abs(last_val - first_val)
                else:  # Should not happen if count >= 2 and numeric series after drop_nulls
                    drift = 0.0
            else:  # count < 2 handled above
                drift = 0.0

            # Ensure return matches (or is compatible with) the hint
            return {
                "stddev": std_dev,
                "range": val_range,
                "drift": drift,
                "count": count,
            }
        except Exception as e:
            logger.error(f"Error calculating {self.name} for column '{col_name}': {e}")
            # Ensure return matches (or is compatible with) the hint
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
        # e.g., value_anomaly_zscore_threshold_2_5 -> 2.5
        parts = metric_instance_name.split("_")
        try:
            # Look for 'threshold' followed by a number (potentially with 'p' for decimal)
            if "threshold" in parts:
                idx = parts.index("threshold")
                if idx + 1 < len(parts):
                    threshold_str = parts[idx + 1].replace("p", ".")
                    return float(threshold_str)
            # Fallback if 'threshold_XpY' pattern isn't found
            return 2.0  # Default Z-score threshold
        except ValueError:
            return 2.0  # Default if conversion fails

    def __call__(self, df: pl.LazyFrame) -> Optional[Dict[str, Any]]:
        # This needs the specific metric name used in config. See previous notes on metric args.
        # Assuming access to self.name (if called as instance) reflects configured name.
        threshold = self._parse_threshold(
            getattr(self, "name", "value_anomaly_zscore_threshold_2p0")
        )  # Use default name with 'p'

        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            # Return type consistent with Dict[str, Any] | None
            return {"is_anomaly": None, "z_score": None, "value": None}
        col_name = col_names[0]

        try:
            if not schema[col_name].is_numeric():
                # Return type consistent with Dict[str, Any] | None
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

            if count < 3:  # Need enough points for meaningful Z-score
                # Return type consistent with Dict[str, Any] | None
                return {
                    "is_anomaly": False,
                    "z_score": None,
                    "value": collected_series.item(-1) if count > 0 else None,
                    "reason": "Insufficient data",
                }

            mean = collected_series.mean()
            std = collected_series.std()
            last_value = collected_series.item(-1)  # Use item() for safety

            is_anomaly: Optional[bool] = None
            z_score: Optional[float] = None

            if (
                std is None or std == 0 or mean is None or last_value is None
            ):  # Check all components
                z_score = (
                    0.0  # Or None? Z-score is undefined if std is 0 or missing values
                )
                is_anomaly = (
                    False  # Can't determine anomaly if stats are missing/invalid
                )
            else:
                z_score = abs(last_value - mean) / std
                is_anomaly = z_score > threshold

            # Return type consistent with Dict[str, Any] | None
            return {
                "is_anomaly": is_anomaly,
                "z_score": z_score,
                "value": last_value,
                "threshold": threshold,
            }

        except Exception as e:
            logger.error(f"Error calculating {self.name} for column '{col_name}': {e}")
            # Return type consistent with Dict[str, Any] | None
            return {"is_anomaly": None, "error": str(e)}
