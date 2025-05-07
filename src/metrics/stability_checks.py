import polars as pl
from quivra.registry import register
from quivra.errors import MetricError
from typing import Optional, Dict, Any

@register
class CrossRunOutputStability:
    """Calculates stability stats (stddev, range, drift) for a value across runs.
       Expects input DataFrame slice from a 'vertical-iter' view,
       grouped by tech_id, ordered by run_id/timestamp, containing one column with the value to check.
    """
    name = "cross_run_output_stability"

    def __call__(self, df: pl.LazyFrame) -> Optional[Dict[str, Optional[float]]]:
        if not df.columns: return {"stddev": None, "range": None, "drift": None, "count": 0}
        col_name = df.columns[0]

        try:
            if not df.schema[col_name].is_numeric():
                # Maybe calculate stability for categorical? (e.g., mode changes?) For now, only numeric.
                return {"stddev": None, "range": None, "drift": None, "count": 0, "error": "Not numeric"}

            collected_series = df.select(pl.col(col_name)).collect().to_series().drop_nulls()
            count = len(collected_series)

            if count < 2:
                return {"stddev": 0.0 if count == 1 else None,
                        "range": 0.0 if count == 1 else None,
                        "drift": 0.0 if count == 1 else None,
                        "count": count}

            std_dev = collected_series.std()
            val_range = collected_series.max() - collected_series.min()
            # Drift: absolute difference between last and first value
            drift = abs(collected_series[-1] - collected_series[0]) if count >= 2 else 0.0

            return {"stddev": std_dev, "range": val_range, "drift": drift, "count": count}
        except Exception as e:
             from quivra.log import logger
             logger.error(f"Error calculating {self.name} for column '{col_name}': {e}")
             return {"stddev": None, "range": None, "drift": None, "count": 0, "error": str(e)}


@register
class ValueAnomalyZScore:
    """Detects if the LAST value in a series (e.g., last run) is an outlier (Z-score > threshold).
       Expects input similar to CrossRunOutputStability (numeric column, ordered by run).
       Requires parameter: threshold (e.g., value_anomaly_zscore_2_5 means Z > 2.5)
    """
    name = "value_anomaly_zscore" # Base name

    def _parse_threshold(self, metric_instance_name: str) -> float:
        # e.g., value_anomaly_zscore_2_5 -> 2.5
        parts = metric_instance_name.split('_')
        try:
            if len(parts) == 5 and parts[0:4] == ['value', 'anomaly', 'zscore', 'threshold']:
                 return float(parts[4].replace('p','.')) # Allow 2p5 notation -> 2.5
            # Default threshold if name doesn't match convention
            return 2.0 # Default Z-score threshold
        except: return 2.0

    def __call__(self, df: pl.LazyFrame) -> Optional[Dict[str, Any]]:
        # This needs the specific metric name used in config. See previous notes on metric args.
        # Assuming access to self.name (if called as instance) reflects configured name.
        threshold = self._parse_threshold(getattr(self, 'name', 'value_anomaly_zscore_2_0'))

        if not df.columns: return {"is_anomaly": None, "z_score": None, "value": None}
        col_name = df.columns[0]

        try:
            if not df.schema[col_name].is_numeric(): return None #{"is_anomaly": None, "error": "Not numeric"}

            collected_series = df.select(pl.col(col_name)).collect().to_series().drop_nulls()
            count = len(collected_series)

            if count < 3: # Need enough points for meaningful Z-score
                return {"is_anomaly": False, "z_score": None, "value": collected_series[-1] if count > 0 else None, "reason": "Insufficient data"}

            mean = collected_series.mean()
            std = collected_series.std()
            last_value = collected_series[-1]

            if std is None or std == 0: # Avoid division by zero
                z_score = 0.0
                is_anomaly = False
            else:
                z_score = abs(last_value - mean) / std
                is_anomaly = z_score > threshold

            return {"is_anomaly": is_anomaly, "z_score": z_score, "value": last_value, "threshold": threshold}

        except Exception as e:
             from quivra.log import logger
             logger.error(f"Error calculating {self.name} for column '{col_name}': {e}")
             return {"is_anomaly": None, "error": str(e)}

# Add Cost/Token Anomaly metric similarly using Z-score or IQR