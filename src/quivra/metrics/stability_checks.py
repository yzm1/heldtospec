# --- src/metrics/stability_checks.py ---
import datetime
from typing import Any

import polars as pl
from polars.exceptions import PolarsError

from quivra.capabilities import MetricInputMode, ScopeCapability
from quivra.log import logger
from quivra.metric_result import MetricResult
from quivra.registry import register


@register
class CrossRunOutputStability:
    """How much a column varies across the slice - its spread.

    Returns the **range** (max - min) as the value: 0.0 means every run
    produced the same output, and larger means less stable. Lower is better, so
    the rule is ``max:``.

    It used to return `value=None` on every path, putting `stddev`, `range` and
    `drift` in `details` only, so a threshold on the stability metric could
    never be evaluated::

        details: {'stddev': 44.25, 'range': 89.0, 'drift': 89.0, 'count': 4}
        value:   None

    `range` rather than `stddev` because it is defined for temporal columns
    too - `stddev` is only computed after a numeric cast - and because it
    bounds `drift`. All three are still in `details`, and for a temporal column
    the range is in seconds.

    `None` remains the value when nothing could be measured: no columns, a
    non-numeric and non-temporal column, or no non-null values. Those carry an
    `error` saying which.
    """

    name = "cross_run_output_stability"
    requires_capabilities: set[ScopeCapability] = {
        ScopeCapability.ACCEPTS_DATASOURCE_GROUPING,
        ScopeCapability.ACCEPTS_DATASOURCE_ORDERING,
        ScopeCapability.ITERATES_OVER_COLUMNS,
    }

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(
                value=None,
                details={
                    "stddev": None,
                    "range": None,
                    "drift": None,
                    "count": 0,
                },
                error="No columns in slice",
            )
        col_name = col_names[0]

        try:
            col_schema_type = schema[col_name]
            if not (col_schema_type.is_numeric() or col_schema_type.is_temporal()):
                logger.warning(
                    f"Metric '{self.name}': Column '{col_name}' (type: {col_schema_type}) is not numeric or temporal."
                )
                return MetricResult(
                    value=None,
                    details={
                        "stddev": None,
                        "range": None,
                        "drift": None,
                        "count": 0,
                    },
                    error=f"Column '{col_name}' not numeric/temporal",
                )

            float_series_for_stddev: pl.Series | None = None
            if col_schema_type.is_numeric():
                try:
                    float_series_for_stddev = (
                        df.select(pl.col(col_name).cast(pl.Float64, strict=False))
                        .collect()
                        .to_series()
                        .drop_nulls()
                    )
                except PolarsError:
                    logger.warning(
                        f"Metric '{self.name}': Column '{col_name}' (numeric) failed to cast to Float64 for stddev. Stddev will be None."
                    )
                    float_series_for_stddev = None

            original_series_for_range_drift = (
                df.select(pl.col(col_name)).collect().to_series().drop_nulls()
            )

            count_for_range_drift = len(original_series_for_range_drift)

            if count_for_range_drift == 0:
                return MetricResult(
                    value=None,
                    details={
                        "stddev": None,
                        "range": None,
                        "drift": None,
                        "count": 0,
                    },
                    error="No non-null values",
                )

            std_dev: float | None = None
            if (
                float_series_for_stddev is not None
                and not float_series_for_stddev.is_empty()
            ):
                count_std = len(float_series_for_stddev)
                if count_std >= 2:
                    std_dev_val = float_series_for_stddev.std()
                    # Ensure std_dev_val is a number before casting to float for Pylance
                    if std_dev_val is not None and isinstance(
                        std_dev_val, (int, float)
                    ):
                        std_dev = float(std_dev_val)
                    else:
                        std_dev = None  # Should not happen if series is Float64
                elif count_std == 1:
                    std_dev = 0.0

            val_range: float | None = None
            drift: float | None = None

            if count_for_range_drift >= 1:
                max_val = original_series_for_range_drift.max()
                min_val = original_series_for_range_drift.min()

                if max_val is not None and min_val is not None:
                    try:
                        if isinstance(max_val, int | float) and isinstance(
                            min_val, int | float
                        ):
                            val_range = float(max_val - min_val)
                        elif isinstance(max_val, datetime.timedelta) and isinstance(
                            min_val, datetime.timedelta
                        ):
                            val_range = (max_val - min_val).total_seconds()
                        elif isinstance(
                            max_val, datetime.date | datetime.datetime
                        ) and isinstance(min_val, datetime.date | datetime.datetime):
                            max_val_dt_aware: datetime.datetime
                            min_val_dt_aware: datetime.datetime
                            if isinstance(max_val, datetime.date) and not isinstance(
                                max_val, datetime.datetime
                            ):
                                max_val_dt_aware = datetime.datetime.combine(
                                    max_val, datetime.time.min
                                )
                            else:
                                max_val_dt_aware = max_val
                            if isinstance(min_val, datetime.date) and not isinstance(
                                min_val, datetime.datetime
                            ):
                                min_val_dt_aware = datetime.datetime.combine(
                                    min_val, datetime.time.min
                                )
                            else:
                                min_val_dt_aware = min_val
                            diff_val = max_val_dt_aware - min_val_dt_aware
                            val_range = diff_val.total_seconds()
                        else:
                            logger.warning(
                                f"Cannot calculate range for column '{col_name}' due to mixed or unsupported types: Max type {type(max_val).__name__}, Min type {type(min_val).__name__}"
                            )
                            val_range = None
                    except TypeError as e:
                        logger.warning(
                            f"TypeError calculating range for column '{col_name}'. Max: {max_val!r}, Min: {min_val!r}. Error: {e}"
                        )
                        val_range = None

            if count_for_range_drift >= 2:
                last_val = original_series_for_range_drift.item(-1)
                first_val = original_series_for_range_drift.item(0)
                if last_val is not None and first_val is not None:
                    try:
                        if isinstance(last_val, int | float) and isinstance(
                            first_val, int | float
                        ):
                            drift = abs(float(last_val - first_val))
                        elif isinstance(last_val, datetime.timedelta) and isinstance(
                            first_val, datetime.timedelta
                        ):
                            drift = abs((last_val - first_val).total_seconds())
                        elif isinstance(
                            last_val, datetime.date | datetime.datetime
                        ) and isinstance(first_val, datetime.date | datetime.datetime):
                            last_val_dt_aware: datetime.datetime
                            first_val_dt_aware: datetime.datetime
                            if isinstance(last_val, datetime.date) and not isinstance(
                                last_val, datetime.datetime
                            ):
                                last_val_dt_aware = datetime.datetime.combine(
                                    last_val, datetime.time.min
                                )
                            else:
                                last_val_dt_aware = last_val
                            if isinstance(first_val, datetime.date) and not isinstance(
                                first_val, datetime.datetime
                            ):
                                first_val_dt_aware = datetime.datetime.combine(
                                    first_val, datetime.time.min
                                )
                            else:
                                first_val_dt_aware = first_val
                            diff_val_drift = last_val_dt_aware - first_val_dt_aware
                            drift = abs(diff_val_drift.total_seconds())
                        else:
                            logger.warning(
                                f"Cannot calculate drift for column '{col_name}' due to mixed or unsupported types: Last type {type(last_val)}, First type {type(first_val)}"
                            )
                            drift = None
                    except TypeError as e:
                        logger.warning(
                            f"TypeError calculating drift for column '{col_name}'. Last: {last_val}, First: {first_val}. Error: {e}"
                        )
                        drift = None
            elif count_for_range_drift == 1:
                val_range = 0.0
                drift = 0.0

            return MetricResult(
                value=val_range,
                details={
                    "stddev": std_dev,
                    "range": val_range,
                    "drift": drift,
                    "count": count_for_range_drift,
                },
            )

        except Exception as e:
            logger.error(
                f"Error calculating {self.name} for column '{col_name}': {e}",
                exc_info=True,
            )
            return MetricResult(
                value=None,
                details={
                    "stddev": None,
                    "range": None,
                    "drift": None,
                    "count": 0,
                },
                error=f"Unexpected error: {e}",
            )


#: The cutoff used when neither the `threshold` parameter nor a
#: `..._threshold_Np0` name supplies one.
DEFAULT_ZSCORE_THRESHOLD = 2.0


@register(
    description=(
        "Whether the last value in a column is a Z-score outlier: 1.0 anomaly, 0.0 not"
    ),
    parameters={
        "threshold": {
            "type": float,
            "required": False,
            "default": None,
            "description": (
                "Absolute Z-score above which the last value counts as an "
                "anomaly. Defaults to 2.0. This used to be readable only out "
                "of a registered metric name like "
                "`value_anomaly_zscore_threshold_3p5`, which no config could "
                "produce."
            ),
        },
    },
)
class ValueAnomalyZScore:
    """Whether the **last** value in the column is a Z-score outlier.

    Returns 1.0 when it is and 0.0 when it is not, so the rule is ``max: 0``.
    `details['is_anomaly']` keeps the boolean, along with the z-score, the
    mean, the standard deviation and the count.

    Only the last value is tested, against the mean and deviation of the whole
    slice - this is a "has the newest run gone strange" check, not an
    outlier count. Use `outlier_count` for that.

    Fewer than three non-null values, or a zero standard deviation, returns 0.0
    with a `reason` in details rather than an error: there is nothing anomalous
    about a column that is too short or perfectly constant.
    """

    name = "value_anomaly_zscore"
    requires_capabilities: set[ScopeCapability] = {
        ScopeCapability.ACCEPTS_DATASOURCE_ORDERING,
        ScopeCapability.ITERATES_OVER_COLUMNS,
    }

    def _parse_threshold(self, metric_instance_name: str) -> float:
        """Read the cutoff out of a registered name like `..._threshold_3p5`.

        This was the *only* way to set it: the metric declared no parameters,
        so `quivra plugins list` showed no knob and no config could reach one.
        A user would have had to register their own subclass with a magic name
        to move it off 2.0. It is kept as a fallback for anyone who did, and
        the `threshold` parameter below is the supported way now.
        """
        parts = metric_instance_name.split("_threshold_")
        if len(parts) > 1:
            try:
                return float(parts[-1].replace("p", "."))
            except ValueError:
                logger.warning(
                    f"Could not parse threshold from '{metric_instance_name}'. Defaulting to 2.0."
                )
        return DEFAULT_ZSCORE_THRESHOLD

    def __call__(
        self, df: pl.LazyFrame, threshold: float | None = None
    ) -> MetricResult:
        metric_name_in_use = getattr(self, "name", ValueAnomalyZScore.name)
        if threshold is None:
            threshold = self._parse_threshold(metric_name_in_use)
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(
                value=None,
                details={
                    "is_anomaly": None,
                    "z_score": None,
                    "value": None,
                    "threshold": threshold,
                },
                error="No columns in slice",
            )
        col_name = col_names[0]

        try:
            if not schema[col_name].is_numeric():
                return MetricResult(
                    value=None,
                    details={
                        "is_anomaly": None,
                        "z_score": None,
                        "value": None,
                        "threshold": threshold,
                    },
                    error=f"Column '{col_name}' not numeric",
                )

            try:
                numeric_series = (
                    df.select(pl.col(col_name).cast(pl.Float64, strict=False))
                    .collect()
                    .to_series()
                    .drop_nulls()
                )
            except PolarsError as e:
                return MetricResult(
                    value=None,
                    details={
                        "is_anomaly": None,
                        "z_score": None,
                        "value": None,
                        "threshold": threshold,
                    },
                    error=f"Cast to numeric (Float64) failed: {e}",
                )

            count = len(numeric_series)
            if count == 0:
                return MetricResult(
                    value=False,
                    details={
                        "is_anomaly": False,
                        "z_score": None,
                        "value": None,
                        "reason": "No non-null numeric values after casting",
                        "threshold": threshold,
                    },
                )

            last_value_any = numeric_series.item(-1) if count > 0 else None
            last_value: float | None = (
                float(last_value_any)
                if isinstance(last_value_any, (int, float))
                else None
            )

            if count < 3:
                return MetricResult(
                    value=False,
                    details={
                        "is_anomaly": False,
                        "z_score": None,
                        "value": last_value,
                        "reason": "Insufficient data for Z-score (less than 3 non-null values)",
                        "threshold": threshold,
                    },
                )

            mean_val_any = numeric_series.mean()
            std_val_any = numeric_series.std()

            mean_val: float | None = (
                float(mean_val_any)
                if mean_val_any is not None and isinstance(mean_val_any, (int, float))
                else None
            )
            std_val: float | None = (
                float(std_val_any)
                if std_val_any is not None and isinstance(std_val_any, (int, float))
                else None
            )

            is_anomaly: bool | None = False
            z_score: float | None = None
            reason_msg: str | None = None

            if std_val is None or mean_val is None or last_value is None:
                reason_msg = "Cannot calculate Z-score (mean, std, or last_value is None after processing)"
                is_anomaly = None
            elif std_val == 0:
                reason_msg = "Cannot calculate Z-score (std is zero, all values likely identical)"
                is_anomaly = False
                z_score = 0.0 if last_value == mean_val else float("inf")
            else:
                z_score = abs(last_value - mean_val) / std_val
                is_anomaly = z_score > threshold

            result_dict: dict[str, Any] = {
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

            return MetricResult(value=is_anomaly, details=result_dict)
        except Exception as e:
            logger.error(
                f"Error calculating {metric_name_in_use} for column '{col_name}': {e}",
                exc_info=True,
            )
            return MetricResult(
                value=None,
                details={
                    "is_anomaly": None,
                    "z_score": None,
                    "value": None,
                    "threshold": threshold,
                },
                error=str(e),
            )


@register(
    description="Detect anomalous row counts by comparing against expected baselines",
    input_mode=MetricInputMode.SLICE,
    parameters={
        "expected_count": {
            "type": int,
            "description": "Expected row count (baseline for comparison)",
            "required": False,
            "default": None,
        },
        "tolerance_percentage": {
            "type": float,
            "description": "Acceptable deviation percentage (e.g., 10.0 for ±10%)",
            "default": 10.0,
            "required": False,
        },
        "min_count": {
            "type": int,
            "description": "Minimum acceptable row count (hard floor)",
            "required": False,
            "default": None,
        },
        "max_count": {
            "type": int,
            "description": "Maximum acceptable row count (hard ceiling)",
            "required": False,
            "default": None,
        },
    },
)
def volume_anomaly(
    df: pl.LazyFrame,
    expected_count: int | None = None,
    tolerance_percentage: float = 10.0,
    min_count: int | None = None,
    max_count: int | None = None,
) -> MetricResult:
    """
    Detect anomalous row counts by comparing against expected baselines.

    This metric helps identify data pipeline issues such as:
    - Missing data loads (row count too low)
    - Duplicate data ingestion (row count too high)
    - Sudden volume changes indicating upstream problems

    Supports three validation modes:
    1. Expected count with tolerance: Checks if row count is within expected ± tolerance%
    2. Min/max bounds: Validates row count falls within hard limits
    3. Combined: Both expected count and hard bounds checks

    Parameters
    ----------
    df : pl.LazyFrame
        The input DataFrame to count rows from.
    expected_count : int, optional
        Expected baseline row count. If provided, actual count is compared
        against this value within tolerance_percentage.
    tolerance_percentage : float, default=10.0
        Acceptable deviation from expected_count as a percentage.
        E.g., 10.0 allows ±10% deviation. Only used if expected_count is set.
    min_count : int, optional
        Hard minimum acceptable row count. If actual count is below this,
        an anomaly is flagged regardless of expected_count.
    max_count : int, optional
        Hard maximum acceptable row count. If actual count exceeds this,
        an anomaly is flagged regardless of expected_count.

    Returns
    -------
    MetricResult
        - value (bool): True if anomaly detected, False otherwise
        - details:
            - actual_count (int): The actual row count
            - expected_count (int | None): The expected baseline
            - min_acceptable (int | None): Lower bound of acceptable range
            - max_acceptable (int | None): Upper bound of acceptable range
            - deviation_percentage (float | None): Actual deviation from expected
            - is_below_min (bool): True if count < hard minimum
            - is_above_max (bool): True if count > hard maximum
            - is_outside_tolerance (bool): True if count outside expected tolerance

    Examples
    --------
    YAML configuration with expected count:

        metrics:
          - metric: volume_anomaly
            expected_count: 10000
            tolerance_percentage: 5.0  # Alert if ±5% from 10k

    YAML configuration with hard bounds:

        metrics:
          - metric: volume_anomaly
            min_count: 1000
            max_count: 50000

    YAML configuration with combined validation:

        metrics:
          - metric: volume_anomaly
            expected_count: 10000
            tolerance_percentage: 10.0
            min_count: 5000   # Absolute floor
            max_count: 20000  # Absolute ceiling

    Quality gate example:

        checks:
          - task: validate_daily_orders
            metric: volume_anomaly
            condition: value == false
            message: "Row count anomaly detected - check data pipeline"
    """
    try:
        # Get actual row count
        actual_count = df.select(pl.len()).collect().item()

        # Initialize anomaly flags
        is_below_min = False
        is_above_max = False
        is_outside_tolerance = False

        # Calculate expected bounds if expected_count provided
        min_acceptable: int | None = None
        max_acceptable: int | None = None
        deviation_percentage: float | None = None

        if expected_count is not None:
            if expected_count == 0:
                # Special case: expected count is zero
                if actual_count == 0:
                    # Perfect match
                    deviation_percentage = 0.0
                    is_outside_tolerance = False
                    min_acceptable = 0
                    max_acceptable = 0
                else:
                    # Any non-zero count is infinite deviation
                    deviation_percentage = float("inf")
                    is_outside_tolerance = True
                    # With zero expected and any tolerance, acceptable range is still just 0
                    min_acceptable = 0
                    max_acceptable = int(
                        expected_count * (1 + tolerance_percentage / 100.0)
                    )
            else:
                # Normal case: non-zero expected count
                tolerance_ratio = tolerance_percentage / 100.0
                min_acceptable = int(expected_count * (1 - tolerance_ratio))
                max_acceptable = int(expected_count * (1 + tolerance_ratio))
                deviation_percentage = (
                    (actual_count - expected_count) / expected_count
                ) * 100.0
                is_outside_tolerance = (
                    actual_count < min_acceptable or actual_count > max_acceptable
                )

        # Check hard bounds
        if min_count is not None:
            is_below_min = actual_count < min_count
            # Update min_acceptable to stricter of the two
            if min_acceptable is None:
                min_acceptable = min_count
            else:
                min_acceptable = max(min_acceptable, min_count)

        if max_count is not None:
            is_above_max = actual_count > max_count
            # Update max_acceptable to stricter of the two
            if max_acceptable is None:
                max_acceptable = max_count
            else:
                max_acceptable = min(max_acceptable, max_count)

        # Determine if any anomaly condition is met
        is_anomaly = is_below_min or is_above_max or is_outside_tolerance

        # Build detailed response
        details: dict[str, Any] = {
            "actual_count": actual_count,
            "expected_count": expected_count,
            "min_acceptable": min_acceptable,
            "max_acceptable": max_acceptable,
            "deviation_percentage": deviation_percentage,
            "is_below_min": is_below_min,
            "is_above_max": is_above_max,
            "is_outside_tolerance": is_outside_tolerance,
        }

        # Add helpful context for debugging
        if is_anomaly:
            reasons = []
            if is_below_min:
                reasons.append(
                    f"Below minimum threshold ({actual_count} < {min_count})"
                )
            if is_above_max:
                reasons.append(
                    f"Above maximum threshold ({actual_count} > {max_count})"
                )
            if is_outside_tolerance and not (is_below_min or is_above_max):
                reasons.append(
                    f"Outside expected tolerance ({deviation_percentage:.2f}% deviation from {expected_count})"
                )
            details["anomaly_reasons"] = reasons

        return MetricResult(value=is_anomaly, details=details)

    except Exception as e:
        logger.error(f"Error calculating volume_anomaly: {e}", exc_info=True)
        return MetricResult(
            value=None,
            details={
                "actual_count": None,
                "expected_count": expected_count,
                "min_acceptable": None,
                "max_acceptable": None,
            },
            error=str(e),
        )
