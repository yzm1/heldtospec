# Built-in Metrics Reference

This document provides a comprehensive reference for all built-in metrics in Quivra. Metrics are organized by category based on their purpose and the type of analysis they perform.

## Table of Contents

- [Overview](#overview)
- [Quick Reference](#quick-reference)
- [Basic Statistics](#basic-statistics)
- [Completeness Metrics](#completeness-metrics)
- [Validity Checks](#validity-checks)
- [Consistency Checks](#consistency-checks)
- [Stability Analysis](#stability-analysis)
- [Correlation Metrics](#correlation-metrics)
- [Parameterized Metrics](#parameterized-metrics)

---

## Overview

Quivra includes 26 built-in metrics across 7 categories. Metrics can be:

- **Non-parameterized:** Simple metrics that require no configuration
- **Parameterized:** Metrics that accept parameters to customize behavior

All metrics operate on Polars LazyFrames and handle missing values gracefully. Most column-level metrics operate on single-column slices created by view strategies.

---

## Quick Reference

### All Metrics (Alphabetical)

| Metric Name | Category | Parameterized | Returns |
|------------|----------|---------------|---------|
| `AdoptionCategoryCheck` | Validity | No | float (%) |
| `business_hours_check` | Temporal | **Yes** | float (%) |
| `column_cardinality` | Completeness | No | int |
| `column_max` | Basic Stats | No | float\|None |
| `column_mean` | Basic Stats | No | float\|None |
| `column_median` | Basic Stats | No | float\|None |
| `column_min` | Basic Stats | No | float\|None |
| `column_null_percentage` | Basic Stats | No | float\|None |
| `column_order_check` | Table | **Yes** | float (0/100) |
| `column_percentile` | Basic Stats | **Yes** | float\|None |
| `column_stddev` | Basic Stats | No | float\|None |
| `column_uniqueness_percentage` | Basic Stats | No | float\|None |
| `cross_run_output_stability` | Stability | No | dict |
| `data_exists_in_slice` | Basic Stats | No | int (0 or 1) |
| `duplicate_row_count` | Completeness | No | int |
| `enum_check` | Validity | **Yes** | float\|None (%) |
| `expr_check` | Validity | **Yes** | float\|None |
| `freshness_check` | Table | **Yes** | float (0/100) |
| `future_date_check` | Validity | No | float (%) |
| `gap_detection` | Temporal | **Yes** | int |
| `judge_expert_score_consistency` | Consistency | No | dict |
| `numeric_precision` | Validity | **Yes** | float (%) |
| `pearson_r` | Correlation | No | dict |
| `partition_balance` | Table | **Yes** | float (0-100) |
| `primary_key_valid` | Table | **Yes** | int |
| `range_check` | Validity | **Yes** | float\|None (%) |
| `regex_match` | Validity | **Yes** | float (%) |
| `row_count` | Basic Stats | No | int |
| `trl_value_range_check_1_9` | Validity | No | float\|None (%) |
| `type_mismatch_check` | Validity | No | float\|None (%) |
| `unique_key_check` | Validity | **Yes** | float\|None (%) |

---

## Basic Statistics

Statistical aggregation metrics for numeric and general column analysis.

### `data_exists_in_slice`

Checks if a DataFrame slice contains any data rows.

- **Returns:** `1` if rows > 0, else `0`
- **Applies to:** Any view strategy
- **Use case:** Verify data exists before computing other metrics

**Example:**
```yaml
tasks:
  - name: check_data_presence
    metrics:
      - data_exists_in_slice
```

---

### `row_count`

Counts the total number of rows in the DataFrame slice.

- **Returns:** `int` - total row count
- **Applies to:** Any view strategy
- **Use case:** Track dataset size, detect empty slices

**Example:**
```yaml
tasks:
  - name: dataset_size
    metrics:
      - row_count
    thresholds:
      row_count:
        min: 100
```

---

### `column_null_percentage`

Calculates the percentage of null values in a column.

- **Returns:** `float` (0-100) or `None`
- **Applies to:** Single-column slices (e.g., `slice_column_iterative`)
- **Use case:** Data completeness validation

**Example:**
```yaml
tasks:
  - name: completeness_check
    view_strategy: slice_column_iterative
    metrics:
      - column_null_percentage
    thresholds:
      column_null_percentage:
        max: 5.0  # Fail if >5% nulls
```

---

### `column_uniqueness_percentage`

Calculates the percentage of unique values in a column.

- **Returns:** `float` (0-100) or `None`
- **Formula:** `(unique_count / non_null_count) * 100`
- **Applies to:** Single-column slices
- **Use case:** Detect high-cardinality columns, check key uniqueness

**Example:**
```yaml
tasks:
  - name: check_primary_keys
    view_strategy: slice_column_iterative
    columns:
      - user_id
      - session_id
    metrics:
      - column_uniqueness_percentage
    thresholds:
      column_uniqueness_percentage:
        min: 100.0  # Must be 100% unique
```

---

### `column_mean`

Calculates the mean of a numeric column, ignoring nulls.

- **Returns:** `float` or `None` (if non-numeric/empty)
- **Applies to:** Numeric columns only
- **Use case:** Central tendency analysis, outlier detection

**Example:**
```yaml
tasks:
  - name: average_scores
    view_strategy: slice_column_iterative
    columns:
      - score
      - rating
    metrics:
      - column_mean
    thresholds:
      column_mean:
        min: 50.0
        max: 100.0
```

---

### `column_stddev`

Calculates the standard deviation of a numeric column.

- **Returns:** `float` or `None`
- **Applies to:** Numeric columns only
- **Use case:** Variability analysis, consistency checks

---

### `column_min`

Calculates the minimum value of a numeric column.

- **Returns:** `float` or `None`
- **Applies to:** Numeric columns only
- **Use case:** Range validation, outlier detection

---

### `column_max`

Calculates the maximum value of a numeric column.

- **Returns:** `float` or `None`
- **Applies to:** Numeric columns only
- **Use case:** Range validation, outlier detection

**Example (min/max together):**
```yaml
tasks:
  - name: validate_ranges
    view_strategy: slice_column_iterative
    columns:
      - temperature_celsius
    metrics:
      - column_min
      - column_max
    thresholds:
      column_min:
        min: -40.0
      column_max:
        max: 60.0
```

---

### `column_median`

Calculates the median value of a numeric column.

- **Returns:** `float` or `None`
- **Applies to:** Numeric columns only
- **Use case:** Robust central tendency (less sensitive to outliers)

---

### `column_percentile` ⚙️

Computes the pth percentile of a numeric column.

- **Returns:** `float` or `None`
- **Applies to:** Numeric columns only
- **Parameterized:** Yes

**Parameters:**
| Name | Type | Required | Description |
|------|------|----------|-------------|
| `p` | int | Yes | Percentile to compute (0-100) |

**Example:**
```yaml
tasks:
  - name: response_time_sla
    view_strategy: slice_column_iterative
    columns:
      - response_time_ms
    metrics:
      - column_percentile:
          p: 95
      - column_percentile:
          p: 99
    thresholds:
      column_percentile:
        max: 500.0  # P95 must be under 500ms
```

---

## Completeness Metrics

Metrics for assessing data coverage and cardinality.

### `duplicate_row_count`

Counts the number of duplicate rows in the dataset.

- **Returns:** `int` - count of duplicate rows (excluding first occurrence)
- **Applies to:** Full dataset view (e.g., `all_rows`)
- **Use case:** Data quality checks, ETL validation

**Example:**
```yaml
tasks:
  - name: check_duplicates
    view_strategy: all_rows
    metrics:
      - duplicate_row_count
    thresholds:
      duplicate_row_count:
        max: 0  # No duplicates allowed
```

---

### `column_cardinality`

Counts the number of unique (distinct) values in a column.

- **Returns:** `int` - count of unique values (includes NULL as distinct)
- **Applies to:** Single-column slices
- **Use case:** Dimensionality analysis, feature engineering

**Example:**
```yaml
tasks:
  - name: category_diversity
    view_strategy: slice_column_iterative
    columns:
      - product_category
      - customer_segment
    metrics:
      - column_cardinality
    thresholds:
      column_cardinality:
        min: 5  # At least 5 categories
```

---

## Validity Checks

Metrics for validating data types, ranges, patterns, and constraints.

### `regex_match` ⚙️

Calculates percentage of non-null values matching a regex pattern.

- **Returns:** `float` (0-100)
- **Applies to:** String columns
- **Parameterized:** Yes

**Parameters:**
| Name | Type | Required | Default | Description |
|------|------|----------|---------|-------------|
| `pattern` | str | Yes | - | Regex pattern to match |
| `case_sensitive` | bool | No | `true` | Case-sensitive matching |

**Example:**
```yaml
tasks:
  - name: validate_ids
    view_strategy: slice_column_iterative
    columns:
      - order_id
    metrics:
      - regex_match:
          pattern: "^ORD-\\d{6}$"
          case_sensitive: true
    thresholds:
      regex_match:
        min: 100.0  # All must match format
```

---

### `range_check` ⚙️

Calculates percentage of values within an inclusive numeric range.

- **Returns:** `float` (0-100) or `None`
- **Applies to:** Numeric columns
- **Parameterized:** Yes

**Parameters:**
| Name | Type | Required | Description |
|------|------|----------|-------------|
| `min` | float | Yes | Inclusive minimum bound |
| `max` | float | Yes | Inclusive maximum bound |

**Example:**
```yaml
tasks:
  - name: validate_scores
    view_strategy: slice_column_iterative
    columns:
      - confidence_score
    metrics:
      - range_check:
          min: 0.0
          max: 1.0
    thresholds:
      range_check:
        min: 99.0  # 99% must be in valid range
```

---

### `numeric_precision` ⚙️

Calculates percentage of values respecting a maximum number of decimal places.

- **Returns:** `float` (0-100) or `None`
- **Applies to:** Numeric columns
- **Parameterized:** Yes

**Parameters:**
| Name | Type | Required | Default | Description |
|------|------|----------|---------|-------------|
| `decimals` | int | No | 2 | Maximum number of decimal places allowed |

**Example:**
```yaml
tasks:
  - name: validate_currency
    view_strategy: slice_column_iterative
    columns:
      - price
    metrics:
      - numeric_precision:
          decimals: 2
    thresholds:
      numeric_precision:
        min: 100.0  # All must have at most 2 decimals
```

---

### `future_date_check`

Calculates percentage of dates that are NOT in the future (i.e., <= current time).

- **Returns:** `float` (0-100)
- **Applies to:** Date/Datetime columns
- **Parameterized:** No

**Example:**
```yaml
tasks:
  - name: validate_dates
    view_strategy: slice_column_iterative
    columns:
      - created_at
    metrics:
      - future_date_check
    thresholds:
      future_date_check:
        min: 100.0  # No future dates allowed
```

---

### `enum_check` ⚙️

Calculates percentage of values in an allowed set.

- **Returns:** `float` (0-100) or `None`
- **Applies to:** Any column type
- **Parameterized:** Yes

**Parameters:**
| Name | Type | Required | Description |
|------|------|----------|-------------|
| `allowed` | list | Yes | List of allowed values |

**Example:**
```yaml
tasks:
  - name: validate_statuses
    view_strategy: slice_column_iterative
    columns:
      - order_status
    metrics:
      - enum_check:
          allowed:
            - pending
            - processing
            - shipped
            - delivered
            - cancelled
    thresholds:
      enum_check:
        min: 100.0  # All must be valid statuses
```

---

### `unique_key_check` ⚙️

Checks percentage of rows with unique key combinations (primary key constraint).

- **Returns:** `float` (0-100) or `None`
- **Applies to:** Full dataset view (requires multiple columns)
- **Parameterized:** Yes

**Parameters:**
| Name | Type | Required | Description |
|------|------|----------|-------------|
| `columns` | list | Yes | List of column names forming the key |

**Example:**
```yaml
tasks:
  - name: validate_composite_key
    view_strategy: all_rows
    metrics:
      - unique_key_check:
          columns:
            - user_id
            - timestamp
    thresholds:
      unique_key_check:
        min: 100.0  # Perfect uniqueness required
```

---

### `type_mismatch_check`

Detects type mismatches in a column (e.g., numeric strings in String columns).

- **Returns:** 
  - String columns: `float` (0-100) - percentage of numeric-looking strings
  - Numeric columns: `0.0` (no mismatch)
  - Other types: `None`
- **Applies to:** Single-column slices
- **Use case:** Data quality, type safety validation

**Example:**
```yaml
tasks:
  - name: detect_type_errors
    view_strategy: slice_column_iterative
    columns:
      - user_name
      - product_description
    metrics:
      - type_mismatch_check
    thresholds:
      type_mismatch_check:
        max: 1.0  # < 1% numeric strings allowed
```

---

### `trl_value_range_check_1_9`

Checks percentage of numeric TRL scores within [1, 9] inclusive.

- **Returns:** `float` (0-100) or `None`
- **Applies to:** Numeric columns (TRL scoring)
- **Use case:** Domain-specific validation for Technology Readiness Levels

**Example:**
```yaml
tasks:
  - name: validate_trl_scores
    view_strategy: slice_column_iterative
    columns:
      - trl_score
    metrics:
      - trl_value_range_check_1_9
    thresholds:
      trl_value_range_check_1_9:
        min: 100.0  # All TRL scores must be valid
```

---

### `AdoptionCategoryCheck`

Checks percentage of values that are valid adoption categories.

- **Returns:** `float` (0-100) or `None`
- **Applies to:** String columns
- **Valid categories:** `Innovators`, `Early Adopters`, `Early Majority`, `Laggards`
- **Use case:** Domain-specific validation for technology adoption analysis

**Example:**
```yaml
tasks:
  - name: validate_adoption_stages
    view_strategy: slice_column_iterative
    columns:
      - adoption_stage
    metrics:
      - AdoptionCategoryCheck
    thresholds:
      AdoptionCategoryCheck:
        min: 95.0
```

---

### `expr_check` ⚙️

Evaluates a custom Polars SQL expression against the data.

- **Returns:** 
  - `float` (0-100) for boolean expressions (percentage of true values)
  - `float` for scalar expressions (e.g., `MEAN(a)`)
  - `None` on error
- **Applies to:** Any scope providing columns referenced in the expression
- **Parameterized:** Yes

**Parameters:**
| Name | Type | Required | Description |
|------|------|----------|-------------|
| `expression` | string | Yes | Polars SQL expression (e.g., `"a > 0"`, `"MEAN(a)"`) |
| `mode` | string | No | `"auto"` | `"boolean"` (returns %), `"scalar"` (returns value), or `"auto"` (infer) |

**Example:**
```yaml
tasks:
  - name: check_positive_values
    scope: table
    metrics:
      - expr_check:
          expression: "revenue > 0"
          mode: boolean
    thresholds:
      expr_check:
        min: 100.0
```

**Shorthand:**
You can use the `expr` field in `AnalysisTask` as a shorthand for this metric:
```yaml
tasks:
  - name: check_positive
    expr: "revenue > 0"
```

---

## Consistency Checks

Metrics for validating relationships between columns.

### `judge_expert_score_consistency`

Calculates statistics on the difference between Judge score and mean Expert score.

- **Returns:** `dict` with keys:
  - `mean_diff`: Average difference
  - `stddev_diff`: Standard deviation of differences
  - `mean_abs_diff`: Average absolute difference
  - `max_abs_diff`: Maximum absolute difference
- **Required columns:** `judge_score`, `mean_expert_score`
- **Applies to:** Full dataset view with specific columns
- **Use case:** Evaluating judge-expert agreement in scoring systems

**Example:**
```yaml
tasks:
  - name: scoring_consistency
    view_strategy: all_rows
    metrics:
      - judge_expert_score_consistency
    thresholds:
      judge_expert_score_consistency:
        mean_abs_diff:
          max: 1.0  # Average difference < 1 point
```

**Return value example:**
```json
{
  "mean_diff": -0.15,
  "stddev_diff": 0.82,
  "mean_abs_diff": 0.67,
  "max_abs_diff": 2.3
}
```

---

## Stability Analysis

Metrics for temporal and cross-run stability analysis.

### `cross_run_output_stability`

Analyzes stability of a numeric/temporal column across multiple data points.

- **Returns:** `dict` with keys:
  - `stddev`: Standard deviation
  - `range`: Max - Min
  - `drift`: Absolute difference between first and last value
  - `count`: Number of non-null values
  - `error`: Error message if applicable
- **Required capabilities:**
  - `ACCEPTS_DATASOURCE_GROUPING`
  - `ACCEPTS_DATASOURCE_ORDERING`
  - `ITERATES_OVER_COLUMNS`
- **Applies to:** Numeric or temporal columns with ordered data
- **Use case:** Monitoring model outputs across runs, detecting drift

**Example:**
```yaml
data_sources:
  - name: model_runs
    file: runs/*.json
    order_by: run_timestamp

tasks:
  - name: output_stability
    view_strategy: slice_column_iterative
    columns:
      - prediction_score
    metrics:
      - cross_run_output_stability
    thresholds:
      cross_run_output_stability:
        stddev:
          max: 0.1  # Low variance required
        drift:
          max: 0.5  # Limited drift from first to last
```

---

## Correlation Metrics

Metrics for analyzing relationships between predictors and targets.

### `pearson_r`

Computes Pearson correlation between each predictor column and a target variable.

- **Returns:** `dict` mapping `{predictor_col: r_value or None}`
- **Applies to:** Custom view strategies that provide predictors (X) and target (y)
- **Use case:** Feature selection, predictor importance analysis

**Example:**
```yaml
tasks:
  - name: feature_correlations
    view_strategy: custom_predictor_target_strategy
    metrics:
      - pearson_r
    thresholds:
      pearson_r:
        min_correlation:
          min: 0.3  # Minimum correlation threshold
```

**Return value example:**
```json
{
  "feature_1": 0.87,
  "feature_2": 0.42,
  "feature_3": -0.15,
  "feature_4": null
}
```

---

 

---

## Table Checks

Metrics that operate on the entire table structure or schema.

### `column_order_check` ⚙️

Checks if columns appear in the expected order.

- **Returns:** `100.0` if correct, `0.0` otherwise
- **Applies to:** Table scope
- **Parameterized:** Yes

**Parameters:**
| Name | Type | Required | Default | Description |
|------|------|----------|---------|-------------|
| `expected_columns` | list | Yes | - | List of column names in expected order |
| `strict` | bool | No | `true` | If true, columns must match exactly. If false, checks relative order of present columns. |

**Example:**
```yaml
tasks:
  - name: validate_schema_order
    scope: table
    metrics:
      - column_order_check:
          expected_columns: [id, name, created_at, updated_at]
          strict: true
```

### `primary_key_valid` ⚙️

Validates that a set of columns forms a valid primary key (unique and non-null).

- **Returns:** `int` (number of invalid rows: duplicates + nulls)
- **Applies to:** Table scope
- **Parameterized:** Yes

**Parameters:**
| Name | Type | Required | Default | Description |
|------|------|----------|---------|-------------|
| `key_columns` | list | Yes | - | List of columns forming the primary key |

**Example:**
```yaml
tasks:
  - name: validate_pk
    scope: table
    metrics:
      - primary_key_valid:
          key_columns: [order_id, line_item_id]
```

### `freshness_check` ⚙️

Checks if the most recent timestamp in a column is within a specified age.

- **Returns:** `100.0` if fresh, `0.0` if stale
- **Applies to:** Table scope
- **Parameterized:** Yes

**Parameters:**
| Name | Type | Required | Default | Description |
|------|------|----------|---------|-------------|
| `timestamp_col` | str | Yes | - | Name of the timestamp column to check |
| `max_age_seconds` | int | Yes | - | Maximum allowed age in seconds |

**Example:**
```yaml
tasks:
  - name: check_freshness
    scope: table
    metrics:
      - freshness_check:
          timestamp_col: updated_at
          max_age_seconds: 3600  # 1 hour
```

### `partition_balance` ⚙️

Checks if partitions are roughly equal sized.

- **Returns:** `float` (0-100). 100.0 = perfectly balanced.
- **Applies to:** Table scope
- **Parameterized:** Yes

**Parameters:**
| Name | Type | Required | Default | Description |
|------|------|----------|---------|-------------|
| `partition_cols` | list | Yes | - | List of columns to partition by |

**Example:**
```yaml
tasks:
  - name: check_balance
    scope: table
    metrics:
      - partition_balance:
          partition_cols: [region]
```

---

## Temporal Metrics

Metrics for validating date and time values.

### `business_hours_check` ⚙️

Calculates percentage of timestamps falling within business hours.

- **Returns:** `float` (0-100)
- **Applies to:** Datetime/Time columns
- **Parameterized:** Yes

**Parameters:**
| Name | Type | Required | Default | Description |
|------|------|----------|---------|-------------|
| `start_hour` | int | No | 9 | Start hour of business day (inclusive) |
| `end_hour` | int | No | 17 | End hour of business day (exclusive) |
| `weekdays_only` | bool | No | `true` | If true, exclude weekends (Sat, Sun) |

**Example:**
```yaml
tasks:
  - name: validate_timestamps
    scope: each_column
    columns: [created_at]
    metrics:
      - business_hours_check:
          start_hour: 8
          end_hour: 18
          weekdays_only: true
```

### `gap_detection` ⚙️

Finds missing time intervals in a time series.

- **Returns:** `int` (count of gaps found)
- **Applies to:** Datetime/Date columns
- **Parameterized:** Yes

**Parameters:**
| Name | Type | Required | Default | Description |
|------|------|----------|---------|-------------|
| `frequency` | str | Yes | - | Expected frequency (e.g. '1h', '1d') |
| `tolerance` | str | No | - | Optional tolerance (e.g. '5m') |

**Example:**
```yaml
tasks:
  - name: check_gaps
    scope: each_column
    columns: [ts]
    metrics:
      - gap_detection:
          frequency: "1h"
          tolerance: "5m"
```
## Parameterized Metrics

Quivra supports parameterized metrics that accept configuration to customize behavior. There are 5 parameterized metrics:

| Metric | Parameters | Use Case |
|--------|------------|----------|
| `column_percentile` | `p` (int) | Compute specific percentiles (P50, P95, P99) |
| `regex_match` | `pattern` (str), `case_sensitive` (bool) | Validate string formats (IDs, emails, codes) |
| `range_check` | `min` (float), `max` (float) | Validate numeric bounds (scores, ages, prices) |
| `enum_check` | `allowed` (list) | Validate categorical values (statuses, types) |
| `unique_key_check` | `columns` (list) | Enforce composite key constraints |

### Configuration Syntax

Parameterized metrics use dictionary syntax in YAML:

```yaml
metrics:
  # Non-parameterized (string)
  - column_mean
  - row_count
  
  # Parameterized (dict)
  - column_percentile:
      p: 95
  - regex_match:
      pattern: "^[A-Z]{2}\\d{4}$"
      case_sensitive: true
```

### Multiple Parameterized Calls

You can call the same metric with different parameters:

```yaml
metrics:
  - column_percentile:
      p: 50  # Median
  - column_percentile:
      p: 95  # P95
  - column_percentile:
      p: 99  # P99
  - range_check:
      min: 0.0
      max: 1.0
  - range_check:
      min: 0.5
      max: 2.0
```

---

## See Also

- [README](../README.md) - Project overview
- [CONFIG_REFERENCE.md](CONFIG_REFERENCE.md) - Configuration reference
- [CUSTOM_METRICS.md](CUSTOM_METRICS.md) - Guide for implementing your own metrics
- [ROADMAP_v1.md](ROADMAP_v1.md) - Future metrics planned for development
- [examples/](../examples/) - Configuration examples using built-in metrics
