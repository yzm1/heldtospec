# Custom metrics development guide

This guide shows you how to create, test, and deploy custom HeldToSpec metrics.
The registry supports domain validation, business rules, and statistical
analysis without changes to the core package.

## Table of contents

- [Overview](#overview)
- [Input Shapes](#input-shapes)
- [Quick Start](#quick-start)
- [Core Patterns](#core-patterns)
- [Parameterized Metrics](#parameterized-metrics)
- [Advanced Features](#advanced-features)
- [Testing Custom Metrics](#testing-custom-metrics)
- [Deployment](#deployment)
- [Real-world Examples](#real-world-examples)
- [Best Practices](#best-practices)
- [Reference](#reference)

---

## Overview

### Why create custom metrics?

Built-in metrics cover common scenarios, but you may need:
- **Domain-specific validation:** Industry standards, regulatory requirements
- **Business logic:** Revenue thresholds, SLA compliance, custom KPIs
- **Advanced analytics:** Custom ML metrics, specialized statistical tests
- **Integration:** Metrics that call external APIs or databases

### Metric lifecycle

1. **Registration:** Use `@register` decorator to add metric to registry
2. **Discovery:** HeldToSpec loads metrics from built-in and custom paths
3. **Configuration:** Users specify metrics in YAML config files
4. **Execution:** Evaluator calls metrics with appropriate data slices
5. **Reporting:** Results are aggregated and validated against thresholds

> **Security Warning:** Custom metrics execute arbitrary Python code. When loading metrics from external sources or shared repositories, ensure you trust the code. Malicious metrics could access file systems, network resources, or environment variables.

---

## Input shapes

Every metric declares the data shape consumed by one call:

| `input_mode` | One invocation receives | Compatible use |
|---|---|---|
| `"column"` | A one-column `LazyFrame` | Default; column-iterating scopes and `column_metrics` rules |
| `"slice"` | The complete slice yielded by the scope | Table, schema, row-count, cross-table, and multi-column checks |
| `"predictor_target"` | A `(predictors, target)` pair | The `correlation` scope |

An iterative scope can mix modes in `checks`: slice metrics run once per
yielded slice and column metrics run once per selected column. A
`column_metrics` rule accepts only column metrics. Planning rejects incompatible
metric/scope combinations before execution.

Declare non-column modes explicitly:

```python
import polars as pl

from heldtospec.capabilities import MetricInputMode
from heldtospec.registry import register


@register(input_mode=MetricInputMode.SLICE)
def my_table_metric(df: pl.LazyFrame) -> int:
    return df.select(pl.len()).collect().item()
```

You can also use the strings `input_mode="slice"` and
`input_mode="predictor_target"`. For compatibility, a metric requiring
`PROVIDES_AGGREGATE_SLICE`/`PROVIDES_FULL_DATASOURCE` or
`PROVIDES_PREDICTOR_TARGET_PAIR` infers the corresponding input mode, but an
explicit declaration is clearer.

---

## Quick start

### Minimal example

Here's a complete custom metric in 5 lines:

```python
from heldtospec.registry import register
import polars as pl


@register(input_mode="slice")
def row_density(df: pl.LazyFrame) -> float:
    """Calculate ratio of rows to columns."""
    collected = df.collect()
    return collected.height / collected.width if collected.width > 0 else 0.0
```

**Save as:** `my_metrics/custom.py`

**Usage in YAML:**
```yaml
validate:
  - name: check_density
    dataset: my_data
    scope: table
    checks:
      - row_density
```

Next, load it. List the module under `metric_packages` in the configuration (`my_metrics.custom` here), or install it as a package with an entry point. See [Deployment](#deployment) for both setups.

---

## Core patterns

HeldToSpec supports two metric patterns: **class-based** and **function-based**.

### Pattern 1: function-based metrics

**When to use:** Simple, stateless metrics with minimal logic

```python
from heldtospec.registry import register
import polars as pl


@register
def column_entropy(df: pl.LazyFrame) -> float | None:
    """Calculate Shannon entropy of a column."""
    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return None

    col_name = col_names[0]
    values = df.select(col_name).collect().to_series()

    # Calculate probability distribution
    value_counts = values.value_counts()
    probabilities = value_counts.select(pl.col("count") / values.len())

    # Shannon entropy in nats: -sum(p * ln(p))
    entropy = probabilities.select(
        (-pl.col("count") * pl.col("count").log()).sum()
    ).item()

    return entropy if entropy is not None else 0.0
```

**Key points:**
- Function name becomes metric name (`column_entropy`)
- First parameter must be `pl.LazyFrame`
- Return a `MetricResult` for new code; the adapter also converts legacy
  scalar, `None`, and dictionary returns
- Handles edge cases (empty data, None values)

---

### Pattern 2: class-based metrics

**When to use:** Metrics with configuration, state, or complex logic

```python
from heldtospec.registry import register
import polars as pl
from heldtospec.log import logger


@register
class RevenueValidation:
    """Validate transaction revenue against business rules."""

    name = "revenue_validation"  # Explicit name (optional, defaults to class name)

    # Class-level configuration
    MIN_REVENUE = 0.01
    MAX_REVENUE = 100000.0

    def __call__(self, df: pl.LazyFrame) -> dict[str, float]:
        """Check percentage of valid transactions."""

        schema = df.collect_schema()
        if "revenue" not in schema.names():
            logger.warning(f"Column 'revenue' not found. Returning default.")
            return {"valid_percentage": 0.0, "below_min": 100.0, "above_max": 0.0}

        stats = df.select(
            [
                pl.col("revenue").is_not_null().sum().alias("total_count"),
                (
                    (pl.col("revenue") >= self.MIN_REVENUE)
                    & (pl.col("revenue") <= self.MAX_REVENUE)
                )
                .sum()
                .alias("valid_count"),
                (pl.col("revenue") < self.MIN_REVENUE).sum().alias("below_min_count"),
                (pl.col("revenue") > self.MAX_REVENUE).sum().alias("above_max_count"),
            ]
        ).collect()

        total = stats.item(0, "total_count")
        if total == 0:
            return {"valid_percentage": 100.0, "below_min": 0.0, "above_max": 0.0}

        return {
            "valid_percentage": (stats.item(0, "valid_count") / total) * 100,
            "below_min": (stats.item(0, "below_min_count") / total) * 100,
            "above_max": (stats.item(0, "above_max_count") / total) * 100,
        }
```

**Key points:**
- Class must implement `__call__(self, df: pl.LazyFrame)`
- Optional `name` attribute (otherwise the class name is used exactly)
- Can have class-level configuration
- Can return dict for multi-value metrics
- Access to `self` for state or configuration

---

## Parameterized metrics

Parameterized metrics accept configuration via `parameters`, enabling flexible, reusable validation logic.

### Basic parameterized metric

```python
from heldtospec.registry import register
import polars as pl


@register(
    description="Check if values exceed a threshold",
    parameters={
        "threshold": {
            "type": float,
            "required": True,
            "description": "Minimum value threshold",
        }
    },
)
def threshold_check(df: pl.LazyFrame, threshold: float) -> float:
    """Calculate percentage of values above threshold."""

    schema = df.collect_schema()
    col_name = schema.names()[0]

    if not schema[col_name].is_numeric():
        return 0.0

    stats = df.select(
        [
            pl.col(col_name).is_not_null().sum().alias("total"),
            (pl.col(col_name) > threshold).sum().alias("above_threshold"),
        ]
    ).collect()

    total = stats.item(0, "total")
    if total == 0:
        return 100.0

    above = stats.item(0, "above_threshold")
    return (above / total) * 100.0
```

**YAML usage:**

A metric that takes parameters is written as a `name`/`parameters` pair. The
bare-mapping shorthand (`- threshold_check:` with the arguments nested under it)
is *not* accepted - `AnalysisTask` forbids unknown keys, so it fails with
`checks.0.ParameterizedMetric.name: Field required`.

```yaml
validate:
  - name: validate_scores
    dataset: my_data
    scope: each_column
    columns:
      confidence_score:
        - name: threshold_check
          parameters:
            threshold: 0.8
    thresholds:
      threshold_check:
        min: 95.0  # 95% must be above 0.8
```

Note that `columns` is a mapping of column name to that column's metric list,
not a list of column names.

---

### Multiple parameters

```python
@register(
    description="Check if values are within a specific range",
    parameters={
        "min_value": {
            "type": float,
            "required": True,
            "description": "Inclusive minimum",
        },
        "max_value": {
            "type": float,
            "required": True,
            "description": "Inclusive maximum",
        },
        "strict": {
            "type": bool,
            "required": False,
            "default": True,
            "description": "If True, return 0 for non-numeric columns",
        },
    },
)
def bounded_range_check(
    df: pl.LazyFrame, min_value: float, max_value: float, strict: bool = True
) -> float | None:
    """Check percentage of values in [min_value, max_value]."""

    schema = df.collect_schema()
    col_name = schema.names()[0]

    if not schema[col_name].is_numeric():
        return 0.0 if strict else None

    if min_value > max_value:
        raise ValueError(f"min_value ({min_value}) > max_value ({max_value})")

    stats = df.select(
        [
            pl.col(col_name).is_not_null().sum().alias("total"),
            ((pl.col(col_name) >= min_value) & (pl.col(col_name) <= max_value))
            .sum()
            .alias("in_range"),
        ]
    ).collect()

    total = stats.item(0, "total")
    if total == 0:
        return 100.0

    in_range = stats.item(0, "in_range")
    return (in_range / total) * 100.0
```

**YAML usage with multiple parameters:**
```yaml
checks:
  - name: bounded_range_check
    parameters:
      min_value: 0.0
      max_value: 1.0
      strict: false
```

---

### Parameter schema format

The `parameters` dictionary defines parameter specifications:

```text
parameters = {
    "param_name": {
        "type": <type>,         # Required: str, int, float, bool, list, dict
        "required": bool,       # Optional: default False
        "default": <value>,     # Required if not required=True
        "description": str      # Optional: human-readable description
    }
}
```

**Example with all options:**
```python
@register(
    input_mode="slice",
    parameters={
        "columns": {
            "type": list,
            "required": True,
            "description": "List of column names to check",
        },
        "allow_nulls": {
            "type": bool,
            "required": False,
            "default": False,
            "description": "Whether to allow null values",
        },
        "max_violations": {
            "type": int,
            "required": False,
            "default": 0,
            "description": "Maximum number of violations allowed",
        },
    },
)
def multi_column_validation(
    df: pl.LazyFrame, columns: list, allow_nulls: bool = False, max_violations: int = 0
) -> dict:
    """Validate multiple columns against constraints."""
    # Skeleton: the body is left out; this example shows the `@register` options.
    pass
```

---

## Advanced features

### Multi-return metrics (dict)

Return dictionaries when a metric computes multiple related values:

```python
@register
def distribution_stats(df: pl.LazyFrame) -> dict[str, float | None]:
    """Calculate distribution statistics for a column."""

    schema = df.collect_schema()
    col_name = schema.names()[0]

    if not schema[col_name].is_numeric():
        return {"mean": None, "median": None, "skewness": None, "kurtosis": None}

    collected = df.select(col_name).collect().to_series()

    # Calculate moments
    mean_val = collected.mean()
    median_val = collected.median()

    # Skewness and kurtosis require custom calculations
    # (simplified example)
    centered = collected - mean_val
    std = collected.std()

    if std == 0:
        return {
            "mean": mean_val,
            "median": median_val,
            "skewness": 0.0,
            "kurtosis": 0.0,
        }

    skewness = (centered**3).mean() / (std**3)
    kurtosis = (centered**4).mean() / (std**4) - 3

    return {
        "mean": float(mean_val) if mean_val is not None else None,
        "median": float(median_val) if median_val is not None else None,
        "skewness": float(skewness) if skewness is not None else None,
        "kurtosis": float(kurtosis) if kurtosis is not None else None,
    }
```

**Threshold checking with dict metrics:**

A metric that returns a dict is collapsed by `MetricResult.from_legacy`: the
**first numeric value** becomes the primary `value` that thresholds are applied
to, and the whole dict is kept in `details`. There is no per-key threshold
syntax - `thresholds: {distribution_stats: {skewness: {...}}}` is rejected with
`Extra inputs are not permitted`, because a `ThresholdRule` has only `min`,
`max` and `eq`.

So order the returned dict with the value you want to gate on first:

```yaml
validate:
  - name: distribution_check
    dataset: my_data
    scope: each_column
    checks:
      - distribution_stats
    thresholds:
      distribution_stats:   # applies to `mean`, the first key returned above
        min: -1.0
        max: 1.0
```

---

### Capabilities-based metrics

Some metrics require specific scope capabilities (e.g., ordered data, grouped data):

```python
from heldtospec.registry import register
from heldtospec.capabilities import ScopeCapability
import polars as pl


@register
class SequentialDriftDetector:
    """Detect drift in sequential data (requires ordering)."""

    name = "sequential_drift"
    requires_capabilities: set[ScopeCapability] = {
        ScopeCapability.ACCEPTS_DATASOURCE_ORDERING,
        ScopeCapability.ITERATES_OVER_COLUMNS,
    }

    def __call__(self, df: pl.LazyFrame) -> dict[str, float | None]:
        """Calculate drift metrics for ordered data."""

        schema = df.collect_schema()
        col_name = schema.names()[0]

        if not schema[col_name].is_numeric():
            return {"drift": None, "trend": None}

        values = df.select(col_name).collect().to_series().drop_nulls()

        if len(values) < 2:
            return {"drift": 0.0, "trend": 0.0}

        # Drift: difference between first and last
        drift = abs(float(values[-1]) - float(values[0]))

        # Trend: linear regression slope (simplified)
        x = pl.Series("x", range(len(values)))
        y = values.cast(pl.Float64)

        # Simple linear fit
        x_mean = x.mean()
        y_mean = y.mean()
        numerator = ((x - x_mean) * (y - y_mean)).sum()
        denominator = ((x - x_mean) ** 2).sum()

        trend = float(numerator / denominator) if denominator != 0 else 0.0

        return {"drift": drift, "trend": trend}
```

**Usage:** Config validation accepts this metric only with scopes that provide
the declared ordering and per-column capabilities, such as `per_group`.

---

## Testing custom metrics

### Unit testing pattern

```python
# tests/test_custom_metrics.py
# Not a runnable example: `my_metrics` is the module you will have written.

import pytest
import polars as pl
from my_metrics.custom import threshold_check, distribution_stats


class TestThresholdCheck:
    """Test suite for threshold_check metric."""
    
    def test_basic_threshold(self):
        """Test basic threshold checking."""
        df = pl.LazyFrame({"values": [0.5, 0.7, 0.9, 1.0, 1.2]})
        result = threshold_check(df, threshold=0.8)
        
        # 3 out of 5 values > 0.8 = 60%
        assert result == 60.0
    
    def test_all_below_threshold(self):
        """Test when all values below threshold."""
        df = pl.LazyFrame({"values": [0.1, 0.2, 0.3]})
        result = threshold_check(df, threshold=0.5)
        
        assert result == 0.0
    
    def test_all_above_threshold(self):
        """Test when all values above threshold."""
        df = pl.LazyFrame({"values": [0.9, 1.0, 1.1]})
        result = threshold_check(df, threshold=0.5)
        
        assert result == 100.0
    
    def test_with_nulls(self):
        """Test with null values."""
        df = pl.LazyFrame({"values": [0.5, None, 0.9, None, 1.2]})
        result = threshold_check(df, threshold=0.8)
        
        # 2 out of 3 non-null values > 0.8 = 66.67%
        assert abs(result - 66.67) < 0.1
    
    def test_empty_dataframe(self):
        """Test with empty dataframe."""
        df = pl.LazyFrame({"values": []}, schema={"values": pl.Float64})
        result = threshold_check(df, threshold=0.5)
        
        assert result == 100.0  # Edge case: no values to fail
    
    def test_non_numeric_column(self):
        """Test with non-numeric column."""
        df = pl.LazyFrame({"values": ["a", "b", "c"]})
        result = threshold_check(df, threshold=0.5)
        
        assert result == 0.0  # Non-numeric returns 0%


class TestDistributionStats:
    """Test suite for distribution_stats metric."""
    
    def test_normal_distribution(self):
        """Test with normal distribution."""
        # Create approximately normal data
        df = pl.LazyFrame({"values": [1, 2, 3, 3, 4, 4, 5, 5, 6, 7]})
        result = distribution_stats(df)
        
        assert result["mean"] is not None
        assert result["median"] is not None
        assert abs(result["skewness"]) < 0.5  # Low skew
    
    def test_non_numeric(self):
        """Test with non-numeric column."""
        df = pl.LazyFrame({"values": ["a", "b", "c"]})
        result = distribution_stats(df)
        
        assert result["mean"] is None
        assert result["median"] is None
```

**Run tests:**
```bash
pytest tests/test_custom_metrics.py -v
```

---

### Integration testing

Test your metrics end-to-end with HeldToSpec:

```python
# tests/integration/test_custom_metrics_integration.py

import polars as pl
import heldtospec
from heldtospec.registry import register


@register(
    description="Percentage of values above a threshold",
    parameters={
        "threshold": {
            "type": float,
            "required": True,
            "description": "Minimum value threshold",
        }
    },
)
def threshold_check(df: pl.LazyFrame, threshold: float) -> float:
    """Calculate percentage of values above threshold."""
    schema = df.collect_schema()
    col_name = schema.names()[0]
    if not schema[col_name].is_numeric():
        return 0.0
    stats = df.select(
        [
            pl.col(col_name).is_not_null().sum().alias("total"),
            (pl.col(col_name) > threshold).sum().alias("above"),
        ]
    ).collect()
    total = stats.item(0, "total")
    if total == 0:
        return 100.0
    return (stats.item(0, "above") / total) * 100.0


def test_threshold_check_integration(tmp_path):
    """Test threshold_check metric in full pipeline."""
    data_file = tmp_path / "test_data.csv"
    data_file.write_text("score\n0.5\n0.7\n0.9\n1.0\n1.2\n")

    config_file = tmp_path / "config.yaml"
    config_file.write_text(f"""
sources:
  - name: test_data
    files:
      - alias: main
        path: {data_file}

validate:
  - name: score_validation
    dataset: test_data
    scope: each_column
    columns:
      score:
        - name: threshold_check
          parameters:
            threshold: 0.8
    thresholds:
      threshold_check:
        min: 50.0
""")

    result = heldtospec.validate(config_file)

    # `results` is a Polars DataFrame with one row per (task, metric, column).
    assert result.passed
    assert result.exit_code == 0
    row = result.results.filter(pl.col("metric") == "threshold_check").row(
        0, named=True
    )
    assert row["column"] == "score"
    assert row["value"] == 60.0  # 3 of 5 values are above 0.8
    assert result.violations == []
```

---

## Deployment

### Method 1: Python package

Create an installable package:

```toml
[project]
name = "my-heldtospec-metrics"
version = "0.1.0"
dependencies = ["heldtospec>=0.4.0,<0.5.0"]

[project.entry-points."heldtospec.metrics"]
my_metrics = "my_metrics"
```

**Install and use:**
```bash
pip install -e /path/to/my_metrics
heldtospec -c config.yaml  # Metrics auto-discovered
```

---

### Method 2: in-project metrics

For project-specific metrics, place them in your project:

```
project/
├── config.yaml
├── data/
└── metrics/
    ├── __init__.py
    └── custom.py
```

Add the importable package to `metric_packages` in the config:

```yaml
metric_packages:
  - metrics
```

The `heldtospec` command does not import from the current directory. From the
project root, run `PYTHONPATH=. heldtospec -c config.yaml` or
`python -m heldtospec -c config.yaml` so `metrics` is importable, or install
the project package first.

---

## Real-world examples

### Example 1: SLA compliance checker

```python
@register(
    description="Check percentage of response times meeting SLA",
    input_mode="slice",
    parameters={
        "sla_ms": {
            "type": float,
            "required": True,
            "description": "SLA threshold in milliseconds",
        },
        "percentile": {
            "type": int,
            "required": False,
            "default": 95,
            "description": "Percentile to check (e.g., 95 for P95)",
        },
    },
)
def sla_compliance(df: pl.LazyFrame, sla_ms: float, percentile: int = 95) -> dict:
    """Check SLA compliance for response times."""

    schema = df.collect_schema()
    if "response_time_ms" not in schema.names():
        return {"compliance_pct": None, "p_value": None, "violations": None}

    col = df.select("response_time_ms").collect().to_series()

    # Calculate percentile value
    p_value = col.quantile(percentile / 100.0)

    # Check compliance
    below_sla = (col <= sla_ms).sum()
    total = col.len()

    compliance_pct = (below_sla / total) * 100 if total > 0 else 100.0

    return {
        "compliance_pct": compliance_pct,
        "p_value": float(p_value),
        "violations": total - below_sla,
    }
```

---

### Example 2: data freshness check

```python
from datetime import datetime, timedelta


@register(
    description="Check if data is fresh (within max_age)",
    input_mode="slice",
    parameters={
        "max_age_hours": {
            "type": int,
            "required": True,
            "description": "Maximum age in hours",
        },
        "timestamp_column": {
            "type": str,
            "required": False,
            "default": "timestamp",
            "description": "Name of timestamp column",
        },
    },
)
def data_freshness_check(
    df: pl.LazyFrame, max_age_hours: int, timestamp_column: str = "timestamp"
) -> dict:
    """Check percentage of records within freshness threshold."""

    schema = df.collect_schema()
    if timestamp_column not in schema.names():
        return {"fresh_pct": None, "oldest_age_hours": None}

    now = datetime.now()
    threshold = now - timedelta(hours=max_age_hours)

    data = df.select(timestamp_column).collect()
    timestamps = data[timestamp_column]

    # Convert to datetime if needed
    if not timestamps.dtype.is_temporal():
        timestamps = pl.Series(
            [datetime.fromisoformat(str(t)) for t in timestamps if t is not None]
        )

    # Check freshness
    fresh_count = (timestamps >= threshold).sum()
    total = timestamps.len()

    fresh_pct = (fresh_count / total) * 100 if total > 0 else 100.0

    # Find oldest record
    oldest = timestamps.min()
    oldest_age_hours = (now - oldest).total_seconds() / 3600 if oldest else 0

    return {"fresh_pct": fresh_pct, "oldest_age_hours": oldest_age_hours}
```

---

### Example 3: anomaly detection metric

```python
@register(
    description="Detect anomalies using IQR method",
    parameters={
        "iqr_multiplier": {
            "type": float,
            "required": False,
            "default": 1.5,
            "description": "IQR multiplier for outlier detection",
        }
    },
)
def iqr_anomaly_detection(df: pl.LazyFrame, iqr_multiplier: float = 1.5) -> dict:
    """Detect anomalies using Interquartile Range method."""

    schema = df.collect_schema()
    col_name = schema.names()[0]

    if not schema[col_name].is_numeric():
        return {"anomaly_pct": None, "anomaly_count": 0}

    values = df.select(col_name).collect().to_series()

    # Calculate quartiles
    q1 = values.quantile(0.25)
    q3 = values.quantile(0.75)
    iqr = q3 - q1

    # Define bounds
    lower_bound = q1 - (iqr_multiplier * iqr)
    upper_bound = q3 + (iqr_multiplier * iqr)

    # Count anomalies
    anomalies = ((values < lower_bound) | (values > upper_bound)).sum()
    total = values.len()

    anomaly_pct = (anomalies / total) * 100 if total > 0 else 0.0

    return {
        "anomaly_pct": anomaly_pct,
        "anomaly_count": int(anomalies),
        "lower_bound": float(lower_bound),
        "upper_bound": float(upper_bound),
    }
```

---

## Best practices

### 1. Lazy evaluation

**CRITICAL: Always work with LazyFrames until the final moment.**

Polars' lazy evaluation is the foundation of HeldToSpec's performance. Avoid unnecessary `.collect()` calls - work with LazyFrames as long as possible:

```python
# ❌ BAD: Collects entire dataframe unnecessarily
def bad_metric(df: pl.LazyFrame) -> float:
    collected = df.collect()  # Forces full materialization
    return collected.height


# ✅ GOOD: Defers collection until the final moment
def good_metric(df: pl.LazyFrame) -> float:
    return df.select(pl.len()).collect().item()
```

#### When to use `.collect()`

**Only collect when:**
- You need the final scalar result (e.g., `.collect().item()`)
- You need to iterate over rows (rare - consider if there's a vectorized alternative)
- You need to inspect actual data values (not schema)

**Never collect when:**
- Building query chains (use `.select()`, `.filter()`, `.with_columns()` instead)
- Checking column names or types (use `.collect_schema()` instead)
- Passing data to other metrics (keep it lazy!)

```python
# ❌ BAD: Multiple unnecessary collections
def wasteful_metric(df: pl.LazyFrame) -> dict:
    schema = df.collect().schema  # ❌ Collected for schema
    count = df.collect().height  # ❌ Collected again
    mean = df.collect()["value"].mean()  # ❌ Third collection!
    return {"count": count, "mean": mean}


# ✅ GOOD: Single collection at the end
def efficient_metric(df: pl.LazyFrame) -> dict:
    schema = df.collect_schema()  # ✅ No collection needed
    result = df.select(
        [pl.len().alias("count"), pl.col("value").mean().alias("mean")]
    ).collect()  # ✅ Single collection
    return result.to_dicts()[0]
```

#### Performance impact

Premature collection can destroy performance:
- Can be substantially slower on large datasets
- Breaks Polars' query optimization
- Forces unnecessary memory allocation
- Prevents predicate pushdown and projection pruning

See [PERFORMANCE.md](PERFORMANCE.md) for measurement and optimization guidance.

#### Common mistakes

```python
def compare_lazy_patterns(df):
    # ❌ Collecting to check if dataframe is empty
    if df.collect().is_empty():
        return None

    # ✅ Use select + collect (much faster)
    if df.select(pl.len()).collect().item() == 0:
        return None

    # ❌ Collecting to get column names
    cols = df.collect().columns

    # ✅ Use collect_schema (instant)
    cols = df.collect_schema().names()

    # ❌ Collecting to filter then process
    filtered = df.collect().filter(pl.col("x") > 0)
    result = filtered.lazy().select(pl.mean("y")).collect()

    # ✅ Keep it lazy throughout
    result = df.filter(pl.col("x") > 0).select(pl.mean("y")).collect()
    return cols, result
```

---

### 2. Error handling

Handle edge cases gracefully:

```python
@register
def robust_metric(df: pl.LazyFrame) -> float | None:
    """Example of robust error handling."""
    
    schema = df.collect_schema()
    col_names = schema.names()
    
    # Check for empty schema
    if not col_names:
        logger.warning("robust_metric: Empty schema, returning None")
        return None
    
    col_name = col_names[0]
    
    # Check column type
    if not schema[col_name].is_numeric():
        logger.warning(f"robust_metric: Non-numeric column '{col_name}'")
        return None
    
    try:
        result = df.select(pl.col(col_name).mean()).collect().item()
        return float(result) if result is not None else None
    except Exception as e:
        logger.error(f"robust_metric failed: {e}", exc_info=True)
        return None
```

---

### 3. Logging

Use HeldToSpec's logger for debugging:

```python
from heldtospec.log import logger


@register
def debug_metric(df: pl.LazyFrame) -> float:
    """Example with debugging logs."""

    logger.debug("debug_metric: Starting execution")

    schema = df.collect_schema()
    logger.debug(f"debug_metric: Schema = {schema}")

    result = df.select(pl.len()).collect().item()
    logger.info(f"debug_metric: Row count = {result}")

    return float(result)
```

---

### 4. Type hints

Use type hints for better IDE support and documentation:

```python
from typing import Optional
import polars as pl


@register
def typed_metric(df: pl.LazyFrame) -> Optional[float]:
    """Fully typed metric function."""
    schema: pl.Schema = df.collect_schema()
    col_names: list[str] = schema.names()

    if not col_names:
        return None

    result: Optional[float] = df.select(pl.len()).collect().item()
    return float(result) if result is not None else None
```

---

### 5. Documentation

Write clear docstrings:

```python
@register(
    description="Calculate Z-score for detecting outliers",
    parameters={
        "threshold": {
            "type": float,
            "required": False,
            "default": 3.0,
            "description": "Z-score threshold (typically 2-3)",
        }
    },
)
def z_score_outliers(df: pl.LazyFrame, threshold: float = 3.0) -> dict:
    """Detect outliers using Z-score method.

    Args:
        df: LazyFrame containing single numeric column
        threshold: Z-score threshold (values beyond ±threshold are outliers)

    Returns:
        Dictionary with:
            - outlier_pct: Percentage of outliers
            - outlier_count: Number of outliers
            - mean: Column mean
            - stddev: Column standard deviation

    Raises:
        ValueError: If threshold is negative

    Examples:
        >>> df = pl.LazyFrame({"values": [1, 2, 3, 100]})
        >>> result = z_score_outliers(df, threshold=1.0)
        >>> result["outlier_count"]
        1
    """
    if threshold < 0:
        raise ValueError(f"threshold must be non-negative, got {threshold}")

    # Skeleton: the computation is left out; this example shows the docstring.
```

---

## Reference

### Registry API

#### The `@register` decorator

```python
# Not a runnable example: the signature of `@register`, for reference.
def register(
    cls_or_fn=None,
    *,
    description: str | None = None,
    category: str | MetricCategory = MetricCategory.OTHER,
    capabilities: set | None = None,
    input_mode: MetricInputMode | str | None = None,
    returns: str = "MetricResult",
    parameters: dict[str, dict[str, Any]] | None = None,
) -> Callable: ...
```

**Parameters:**
- `cls_or_fn`: Class or function to register (auto-filled when used as decorator)
- `description`: Human-readable metric description
- `category`: Metric category (use `MetricCategory` enum or string, default: "other")
- `capabilities`: Set of `ScopeCapability` requirements for the metric
- `input_mode`: Per-call input shape: `column` (default), `slice`, or `predictor_target`
- `returns`: Type description of return value (default: "MetricResult")
- `parameters`: Parameter schema for parameterized metrics

**Returns:** Registered callable

---

### Metric categories

Use the `MetricCategory` enum for standardized categorization:

```python
from heldtospec.registry import MetricCategory

# Available categories:
MetricCategory.BASIC_STATS  # Statistical measures (mean, median, std, min, max)
MetricCategory.COMPLETENESS  # Data presence checks (null %, row counts)
MetricCategory.VALIDITY  # Data format validation (range, enum, regex)
MetricCategory.CONSISTENCY  # Cross-record consistency (stability, anomalies)
MetricCategory.UNIQUENESS  # Uniqueness and cardinality metrics
MetricCategory.CORRELATION  # Correlation analysis (Pearson r)
MetricCategory.QUALITY  # LLM/ML quality assessment
MetricCategory.NETWORK  # Network/URL validation
MetricCategory.OTHER  # Miscellaneous (default)
```

**Example usage:**
```python
import polars as pl

from heldtospec.metric_result import MetricResult
from heldtospec.registry import register, MetricCategory


@register(
    category=MetricCategory.COMPLETENESS,
    description="Percentage of null values in a column",
)
class ColumnNullPercentage:
    name = "column_null_percentage"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        # Skeleton: the body is left out; this example shows the category.
        pass
```

---

### Metric function signature

**Non-parameterized (MetricResult):**
```python
from heldtospec.metric_result import MetricResult


def metric_name(df: pl.LazyFrame) -> MetricResult:
    return MetricResult(value=42.5)
```

**Legacy non-parameterized (still supported):**
```python
def metric_name(df: pl.LazyFrame) -> float | int | dict | None:
    return 42.5
```

**Parameterized:**
```python
# Not a runnable example: the shape every metric function follows.
def metric_name(
    df: pl.LazyFrame,
    param1: type1,
    param2: type2 = default,
) -> MetricResult:
    return MetricResult(value=result)
```

---

### MetricResult object

Always prefer returning `MetricResult` for new metrics:

```python
from heldtospec.metric_result import MetricResult

MetricResult(
    value=85.0,  # Primary metric value (required)
    details={"min": 10, "max": 100},  # Additional information (optional)
    error="Error message",  # Error details if failed (optional)
    metadata={"time_ms": 123},  # Execution metadata (optional)
)
```

---

### Parameter schema format

```text
{
    "param_name": {
        "type": <Python type>,      # str, int, float, bool, list, dict
        "required": bool,            # True if parameter must be provided
        "default": <value>,          # Default value (required if not required)
        "description": str           # Human-readable description
    }
}
```

---

### Capabilities

Input modes and scope capabilities are separate declarations. Import both from
`heldtospec.capabilities` when needed:

```python
from heldtospec.capabilities import MetricInputMode, ScopeCapability

input_mode = MetricInputMode.COLUMN

requires_capabilities: set[ScopeCapability] = {
    ScopeCapability.ACCEPTS_DATASOURCE_GROUPING,
    ScopeCapability.ACCEPTS_DATASOURCE_ORDERING,
    ScopeCapability.ITERATES_OVER_COLUMNS,
}
```

---

## See also

- [Project overview](index.md)
- [METRICS.md](METRICS.md) - Built-in metrics reference
- [CONFIG_REFERENCE.md](CONFIG_REFERENCE.md) - Configuration reference
- [src/heldtospec/registry.py](https://github.com/yzm1/heldtospec/blob/main/src/heldtospec/registry.py) - Registry implementation
- [src/heldtospec/metric_loader.py](https://github.com/yzm1/heldtospec/blob/main/src/heldtospec/metric_loader.py) - Metric discovery
- [Examples](examples.md) - Example configurations
