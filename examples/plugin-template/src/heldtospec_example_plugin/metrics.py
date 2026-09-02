"""Example custom metrics for HeldToSpec.

This module demonstrates how to create custom metrics using the @register decorator.
All @register decorated callables in this module are automatically discovered when
the plugin is installed via the heldtospec.metrics entry point.

Two patterns are shown:
1. Simple class-based metrics (no parameters required)
2. Function-based parameterized metrics (parameters passed via YAML config)
"""

import polars as pl

from heldtospec.metric_result import MetricResult
from heldtospec.registry import MetricCategory, register

# -----------------------------------------------------------------------------
# Pattern 1: Simple class-based metric (no required parameters)
# -----------------------------------------------------------------------------


@register(
    description="Counts rows with values above a threshold",
    category=MetricCategory.BASIC_STATS,
    parameters={
        "threshold": {
            "type": float,
            "required": False,
            "default": 0.0,
            "description": "Only values greater than this threshold are counted",
        },
    },
)
class CountAboveThreshold:
    """
    Counts the number of rows where the column value exceeds a threshold.

    This is a simple metric that uses a default threshold but can be
    overridden via parameters.

    Usage in a validation task's column mapping:
        columns:
          score:
            - name: example.count_above_threshold
              parameters:
                threshold: 90.0
    """

    name = "example.count_above_threshold"

    def __call__(self, df: pl.LazyFrame, threshold: float = 0.0) -> MetricResult:
        """Count rows above threshold."""
        schema = df.collect_schema()
        col_names = schema.names()

        if not col_names:
            return MetricResult(value=None, error="Empty schema")

        col_name = col_names[0]

        try:
            count = (
                df.filter(pl.col(col_name) > threshold)
                .select(pl.len())
                .collect()
                .item()
            )
            return MetricResult(
                value=int(count),
                details={"column": col_name, "threshold": threshold},
            )
        except Exception as e:
            return MetricResult(value=None, error=str(e))


# -----------------------------------------------------------------------------
# Pattern 2: Function-based parameterized metrics
# Parameters are declared in the @register decorator and passed as kwargs
# -----------------------------------------------------------------------------


@register(
    description="Calculates the mean deviation from an expected value",
    category=MetricCategory.BASIC_STATS,
    parameters={
        "expected": {
            "type": float,
            "required": True,
            "description": "The expected value to compare against",
        },
    },
)
def mean_deviation(df: pl.LazyFrame, expected: float) -> MetricResult:
    """
    Calculates the mean absolute deviation from an expected value.

    This is an example parameterized metric that takes an 'expected' parameter
    from the YAML configuration and computes how far the mean of the column
    deviates from that expected value.

    Usage in a validation task's column mapping:
        columns:
          value:
            - name: mean_deviation
              parameters:
                expected: 100.0
    """
    schema = df.collect_schema()
    col_names = schema.names()

    if not col_names:
        return MetricResult(value=None, error="Empty schema")

    col_name = col_names[0]

    try:
        collected = df.select(pl.col(col_name).mean()).collect()
        if collected.is_empty():
            return MetricResult(value=None)

        actual_mean = collected.item()
        if actual_mean is None:
            return MetricResult(value=None)

        deviation = abs(float(actual_mean) - expected)
        return MetricResult(
            value=deviation,
            details={
                "actual_mean": float(actual_mean),
                "expected": expected,
                "deviation": deviation,
            },
        )
    except Exception as e:
        return MetricResult(value=None, error=str(e))


@register(
    description="Checks if values fall within a percentage tolerance of expected",
    category=MetricCategory.VALIDITY,
    parameters={
        "expected": {
            "type": float,
            "required": True,
            "description": "The expected value",
        },
        "tolerance_pct": {
            "type": float,
            "required": False,
            "default": 10.0,
            "description": "Tolerance percentage (default: 10%)",
        },
    },
)
def within_tolerance(
    df: pl.LazyFrame, expected: float, tolerance_pct: float = 10.0
) -> MetricResult:
    """
    Checks the percentage of values within a tolerance of expected.

    Returns the percentage of values that are within tolerance_pct% of
    the expected value.

    Usage in a validation task's column mapping:
        columns:
          measurement:
            - name: within_tolerance
              parameters:
                expected: 50.0
                tolerance_pct: 5.0
    """
    schema = df.collect_schema()
    col_names = schema.names()

    if not col_names:
        return MetricResult(value=None, error="Empty schema")

    col_name = col_names[0]
    tolerance = expected * (tolerance_pct / 100.0)
    lower_bound = expected - tolerance
    upper_bound = expected + tolerance

    try:
        result = (
            df.select(
                pl.col(col_name)
                .is_between(lower_bound, upper_bound)
                .mean()
                .alias("pct_within")
            )
            .collect()
            .item()
        )

        if result is None:
            return MetricResult(value=None)

        pct = float(result) * 100.0
        return MetricResult(
            value=pct,
            details={
                "expected": expected,
                "tolerance_pct": tolerance_pct,
                "lower_bound": lower_bound,
                "upper_bound": upper_bound,
                "pct_within_tolerance": pct,
            },
        )
    except Exception as e:
        return MetricResult(value=None, error=str(e))
