# --- src/metrics/stability_checks.py ---
import datetime
import decimal
import math
from typing import Any

import polars as pl
from polars.exceptions import PolarsError

from heldtospec.capabilities import MetricInputMode, ScopeCapability
from heldtospec.log import logger
from heldtospec.metric_result import MetricResult
from heldtospec.registry import register


def _empty_stability(error: str) -> MetricResult:
    return MetricResult(
        value=None,
        details={"stddev": None, "range": None, "drift": None, "count": 0},
        error=error,
    )


def _numeric_series(df: pl.LazyFrame, column: str) -> pl.Series | None:
    try:
        return (
            df.select(pl.col(column).cast(pl.Float64, strict=False))
            .collect()
            .to_series()
            .drop_nulls()
        )
    except PolarsError:
        logger.warning(
            "Column '%s' failed to cast to Float64; stddev is unavailable.", column
        )
        return None


def _series_stddev(series: pl.Series | None) -> float | None:
    if series is None or series.is_empty():
        return None
    if len(series) == 1:
        return 0.0
    value = series.std()
    return float(value) if isinstance(value, int | float) else None


def _as_datetime(value: datetime.date | datetime.datetime) -> datetime.datetime:
    if isinstance(value, datetime.datetime):
        return value
    return datetime.datetime.combine(value, datetime.time.min)


def _from_midnight(value: datetime.time) -> datetime.datetime:
    """A clock time on an arbitrary fixed day, so two of them can be subtracted.

    The day chosen does not matter and never leaves this function: both
    operands get the same one, so it cancels in the difference.
    """
    return datetime.datetime.combine(datetime.date.min, value)


#: What the first branch of `_distance` can subtract. `decimal.Decimal` is
#: here because polars reports a `Decimal` column as numeric and hands back
#: `decimal.Decimal` objects, which are not `int` or `float` -- so a money
#: column, the most natural thing to run a stability check on, fell all the way
#: through to the unsupported-types branch.
_NUMBERS = (int, float, decimal.Decimal)


def _distance(end: Any, start: Any, *, absolute: bool) -> float:
    if isinstance(end, _NUMBERS) and isinstance(start, _NUMBERS):
        # Converted before subtracting, not after: `float - Decimal` is not a
        # supported operation in Python, and nothing in the signature stops
        # the two arguments being of different kinds. The result is a float
        # either way, so nothing is lost by widening first.
        value = float(end) - float(start)
    elif isinstance(end, datetime.timedelta) and isinstance(start, datetime.timedelta):
        value = (end - start).total_seconds()
    elif isinstance(end, datetime.time) and isinstance(start, datetime.time):
        # A polars `Time` column reaches here, and it satisfies the metric's
        # own `is_temporal()` guard, so refusing it would be the guard letting
        # through what the arithmetic cannot take. It used to: the pair fell to
        # the `else` below, `_safe_distance` logged and returned None, and the
        # metric reported `value=None` with no `error` -- against a docstring
        # promising that every unmeasurable case carries one. Seconds, like the
        # other three temporal branches.
        value = (_from_midnight(end) - _from_midnight(start)).total_seconds()
    elif isinstance(end, datetime.date | datetime.datetime) and isinstance(
        start, datetime.date | datetime.datetime
    ):
        value = (_as_datetime(end) - _as_datetime(start)).total_seconds()
    else:
        raise TypeError(
            f"unsupported value types {type(end).__name__}/{type(start).__name__}"
        )
    return abs(value) if absolute else value


def _safe_distance(
    end: Any, start: Any, *, absolute: bool, label: str, column: str
) -> float | None:
    if end is None or start is None:
        return None
    try:
        return _distance(end, start, absolute=absolute)
    except TypeError as exc:
        logger.warning("Cannot calculate %s for column '%s': %s", label, column, exc)
        return None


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
        columns = schema.names()
        if not columns:
            return _empty_stability("No columns in slice")
        column = columns[0]
        try:
            dtype = schema[column]
            if not (dtype.is_numeric() or dtype.is_temporal()):
                logger.warning(
                    "Metric '%s': Column '%s' (type: %s) is not numeric or temporal.",
                    self.name,
                    column,
                    dtype,
                )
                return _empty_stability(f"Column '{column}' not numeric/temporal")

            numeric = _numeric_series(df, column) if dtype.is_numeric() else None
            original = df.select(pl.col(column)).collect().to_series().drop_nulls()
            count = len(original)
            if count == 0:
                return _empty_stability("No non-null values")

            stddev = _series_stddev(numeric)
            value_range: float | None
            drift: float | None
            if count == 1:
                value_range = drift = 0.0
            else:
                value_range = _safe_distance(
                    original.max(),
                    original.min(),
                    absolute=False,
                    label="range",
                    column=column,
                )
                drift = _safe_distance(
                    original.item(-1),
                    original.item(0),
                    absolute=True,
                    label="drift",
                    column=column,
                )
            if value_range is None:
                # The docstring promises that every case returning no value
                # says why. A type the arithmetic cannot take used to be the
                # exception: a log line went to the operator's terminal and the
                # result carried `value=None` with `error=None`, which reads
                # downstream as "measured, nothing to report".
                return _empty_stability(
                    f"Column '{column}' ({dtype}) holds values that cannot be "
                    f"subtracted, so its spread cannot be measured."
                )
            return MetricResult(
                value=value_range,
                details={
                    "stddev": stddev,
                    "range": value_range,
                    "drift": drift,
                    "count": count,
                },
            )
        except Exception as exc:
            logger.error(
                "Error calculating %s for column '%s': %s",
                self.name,
                column,
                exc,
                exc_info=True,
            )
            return _empty_stability(f"Unexpected error: {exc}")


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
        so `heldtospec plugins list` showed no knob and no config could reach one.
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
            elif not math.isfinite(mean_val) or not math.isfinite(std_val):
                # A NaN or an infinity anywhere in the column makes one or both
                # statistics non-finite, and `nan > threshold` is False -- so
                # this reported `is_anomaly=False` and returned `False` as its
                # value: a clean "checked, and fine" for a column it could not
                # read at all.
                #
                #   [10.0] * 10 + [1000.0]                -> anomaly
                #   the same column with one NaN appended -> not an anomaly
                #
                # `value` is the verdict a rule gates on, so the run passed.
                # Same family as `outlier_count`, `column_skewness` and
                # `column_kurtosis` in `metrics/stats.py`, and answered the
                # same way: unmeasurable, not fine. `isfinite` on both rather
                # than `isnan` on either, because two values at opposite ends
                # of the float range leave the mean finite and only the
                # deviation infinite.
                reason_msg = (
                    "Cannot calculate Z-score: the column holds NaN or "
                    "infinity, so its mean and standard deviation are not "
                    "finite. Filter or fill those values first."
                )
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
    """Report whether row count violates tolerance or hard bounds.

    The result details include the actual and expected counts, effective bounds,
    percentage deviation, and the individual anomaly flags.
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
