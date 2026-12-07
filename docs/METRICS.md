# Built-in metrics reference

This document is a reference for the metrics built into HeldToSpec itself,
organised by category. It does **not** cover the optional packages under
`packages/`, which register metrics of their own once installed. They are not
published to PyPI and install only from a clone of the repository.

| Package | Metrics it adds |
|---|---|
| `heldtospec-ml` | `linreg_r2` |
| `heldtospec-llm` | `reasoning_consistency_heuristic`, `reasoning_quality_assessment_llm` |

Those are documented in each package's own README and in
[Features](FEATURES.md). `heldtospec plugins list` shows everything registered in
your environment, which is the answer that accounts for both.

## Table of contents

- [Overview](#overview)
- [Quick Reference](#quick-reference)
- [Basic Statistics](#basic-statistics)
- [Completeness](#completeness)
- [Validity Checks](#validity-checks)
- [Referential Integrity](#referential-integrity)
- [Table Health](#table-health)
- [Advanced & Stability](#advanced-stability)
- [Research & Experimental](#research-experimental)

---

## Overview

HeldToSpec includes 83 registered core metric names across several categories. One
of those names, `ResearchSourceUrlValidity`, is a compatibility alias for the
snake-case spelling.

- **Non-parameterized:** Simple metrics that require no configuration
- **Parameterized:** Metrics that accept parameters to customize behavior

Every metric has an input shape used during planning and dispatch:

- **Column:** the default; one invocation receives one selected column.
- **Slice:** one invocation receives the complete yielded slice. The registered
  slice metrics are `cardinality_match`, `cardinality_ratio`,
  `cardinality_violations`, `column_existence`, `column_order_check`,
  `composite_key_unique`, `correlation_bounds`, `data_age_hours`,
  `data_exists_in_slice`, `duplicate_row_count`, `expr_check`,
  `foreign_key_null_rate`, `freshness_check`, `join_cardinality`,
  `join_key_uniqueness`, `judge_expert_score_consistency`, `ks_test`,
  `lookup_coverage`, `no_extra_columns`, `orphan_count`, `orphan_rows`,
  `partition_balance`, `population_stability_index`, `primary_key_valid`,
  `referential_integrity`, `referential_integrity_legacy`,
  `referential_integrity_percentage`, `row_count`, `row_count_range`,
  `schema_drift`, `schema_match`, `timestamp_ordering`, `unique_key_check`, and
  `volume_anomaly`.
- **Predictor/target:** `pearson_r` receives the pair emitted by the
  `correlation` scope.

`heldtospec --list-metrics` reports the input shape for installed core and plugin
metrics. Null and empty-input semantics are metric-specific; consult the
individual metric description before choosing a threshold.

---

## Quick reference

### All metrics (alphabetical)

| Metric Name | Category | Description |
|------------|----------|-------------|
| `allowed_values` | Validity | Checks if values are in a whitelist. |
| `business_hours_check` | Table | Checks if timestamps are within business hours. |
| `cardinality_match` | Integrity | Checks detected join cardinality against an expected type. |
| `cardinality_ratio` | Integrity | Calculates FK:PK ratio (children per parent). |
| `cardinality_violations` | Integrity | Counts keys that violate an expected cardinality. |
| `column_cardinality` | Completeness | Counts unique values. |
| `column_entropy` | Advanced | Shannon entropy of a value distribution. |
| `column_existence` | Completeness | Checks if columns exist. |
| `column_kurtosis` | Advanced | Kurtosis of a numeric distribution. |
| `column_length_stats` | Basic Stats | String length statistics. |
| `column_max` | Basic Stats | Max value. |
| `column_max_length` | Basic Stats | Max string length. |
| `column_mean` | Basic Stats | Mean value. |
| `column_median` | Basic Stats | Median value. |
| `column_min` | Basic Stats | Min value. |
| `column_min_length` | Basic Stats | Min string length. |
| `column_null_percentage` | Basic Stats | Percentage of nulls. |
| `column_order_check` | Table | Checks column order. |
| `column_percentile` | Basic Stats | Computes p-th percentile. |
| `column_skewness` | Advanced | Skewness of a numeric distribution. |
| `column_stddev` | Basic Stats | Standard deviation. |
| `column_sum` | Basic Stats | Sum of values. |
| `column_uniqueness_percentage` | Basic Stats | Percentage of unique values. |
| `composite_key_unique` | Integrity | Checks uniqueness of composite key. |
| `correlation_bounds` | Advanced | Checks correlation between columns. |
| `cross_run_output_stability` | Stability | Stability of ordered data. |
| `data_age_hours` | Table | Age in hours since the newest timestamp. |
| `data_exists_in_slice` | Basic Stats | Checks if data exists. |
| `date_format_consistency` | Validity | Checks date format. |
| `duplicate_row_count` | Completeness | Counts duplicate rows. |
| `duplicate_timestamps` | Completeness | Counts duplicate timestamps. |
| `email_format` | Validity | Validates email format. |
| `encoding_check` | Validity | Checks for encoding errors. |
| `enum_check` | Validity | Checks values against allowed set. |
| `expr_check` | Experimental | Evaluates Polars expression. |
| `forbidden_values` | Validity | Checks against forbidden blacklist. |
| `foreign_key_null_rate` | Integrity | Null rate in foreign keys. |
| `freshness_check` | Table | Checks data freshness. |
| `future_date_check` | Validity | Checks for future dates. |
| `gap_detection` | Completeness | Detects gaps in time series. |
| `join_key_uniqueness` | Integrity | Pre-join validation of key uniqueness. |
| `json_parseable` | Validity | Checks if strings are valid JSON. |
| `join_cardinality` | Integrity | Detects whether a relationship is 1:1, 1:N, N:1, or N:M. |
| `judge_expert_score_consistency` | Research | Consistency of judge vs expert scores. |
| `ks_test` | Advanced | Kolmogorov-Smirnov distance between two numeric columns. Requires `heldtospec[stats]` (SciPy). |
| `late_arriving_data` | Completeness | Checks for late data. |
| `leading_trailing_whitespace` | Validity | Checks for whitespace issues. |
| `lookup_coverage` | Integrity | Percentage of parent values referenced. |
| `monotonic_check` | Advanced | Checks monotonic increase/decrease. |
| `no_extra_columns` | Completeness | Checks for unexpected columns. |
| `numeric_precision` | Validity | Checks decimal precision. |
| `orphan_count` | Integrity | Count of orphan foreign keys. |
| `orphan_rows` | Integrity | Returns orphan rows. |
| `outlier_count` | Advanced | Counts outliers (IQR/Z-score). |
| `partition_balance` | Table | Checks partition balance. |
| `pearson_r` | Correlation | Pearson correlation from predictor columns to a target. |
| `percentile_bounds` | Advanced | Checks if percentile is in range. |
| `phone_format` | Validity | Validates phone number format. |
| `primary_key_valid` | Integrity | Validates primary key (unique/non-null). |
| `population_stability_index` | Advanced | Population Stability Index between two columns. |
| `range_check` | Validity | Checks basic numeric range. |
| `referential_integrity` | Integrity | Checks FK existence in parent. |
| `referential_integrity_legacy` | Integrity | Legacy FK check. |
| `referential_integrity_percentage` | Integrity | Percentage of FK violations. |
| `regex_match` | Validity | Regex pattern matching. |
| `research_source_hallucination_proxy` | Experimental | Substring/length heuristic for citations. Not an LLM check. |
| `research_source_url_validity` | Research | HTTP-checks URLs in a column. Makes outbound network requests; requires `allow_network: true`. |
| `ResearchSourceUrlValidity` | Research | Compatibility alias for `research_source_url_validity`. |
| `row_count` | Basic Stats | Total row count. |
| `row_count_range` | Basic Stats | Checks if row count is in range. |
| `schema_drift` | Table | Compares the current schema with a reference schema. |
| `schema_match` | Table | Checks schema consistency. |
| `sequence_gaps` | Completeness | Detects gaps in integer sequence. |
| `string_length_range` | Basic Stats | Checks string length range. |
| `timestamp_ordering` | Table | Checks timestamp ordering. |
| `type_mismatch_check` | Validity | Percentage of values stored as the wrong type. **Higher is worse.** |
| `unique_key_check` | Integrity | Checks uniqueness of keys. |
| `url_format` | Validity | Validates URL format. |
| `uuid_format` | Validity | Validates UUID format. |
| `value_anomaly_zscore` | Stability | Z-Score anomaly detection. |
| `value_range` | Validity | Counts rows outside one or two configured bounds. |
| `volume_anomaly` | Stability | Compares row count with an expected baseline. |
| `zero_variance_check` | Advanced | Checks for constant columns. |

---

## Basic statistics

Statistical aggregation metrics for numeric and general column analysis.

- **`column_length_stats`**: Compute string length statistics (min/max/avg).
- **`column_max`**: Calculates the maximum value.
- **`column_max_length`**: Calculates the maximum string length.
- **`column_mean`**: Calculates the mean.
- **`column_median`**: Calculates the median.
- **`column_min`**: Calculates the minimum value.
- **`column_min_length`**: Calculates the minimum string length.
- **`column_null_percentage`**: Calculates the percentage of null values.
- **`column_percentile`** (Param: `p`): Computes the p-th percentile.
- **`column_stddev`**: Calculates standard deviation.
- **`column_sum`**: Calculates the sum.
- **`column_uniqueness_percentage`**: Calculates percentage of unique values.
- **`data_exists_in_slice`**: Checks if slice contains data (returns 0 or 1).
- **`row_count`**: Counts total rows.
- **`row_count_range`**: Checks if row count is within expected range.
- **`string_length_range`**: Checks if string lengths are within range.

## Completeness

Metrics for assessing data coverage, gaps, and missing elements.

- **`column_cardinality`**: Counts distinct values.
- **`column_existence`**: Checks if specified columns exist.
- **`duplicate_row_count`**: Counts duplicate rows.
- **`duplicate_timestamps`**: Counts duplicate timestamps.
- **`gap_detection`** (Param: `frequency`, `tolerance`): Finds missing intervals in time series.
- **`late_arriving_data`** (Param: `cutoff_timestamp`): Checks for data arriving after cutoff.
- **`no_extra_columns`**: Checks that no unexpected columns exist.
- **`sequence_gaps`** (Param: `step`): Detects gaps in integer sequences.

## Validity checks

Metrics for validating data types, formats, and value constraints.

> **Two scales live in this section, and the value alone does not say which.**
> Six metrics report a **fraction from 0 to 1**; six report a **percentage from
> 0 to 100**. A threshold written on the wrong scale is accepted silently, and
> one direction fails open: `regex_match: {min: 0.95}` reads as "at least 95%"
> but passes on 25% matching, because `regex_match` returns `25.0` and
> `25.0 >= 0.95`. The other direction fails closed - `email_format: {min: 95}`
> can never be satisfied, because that metric never exceeds `1.0`.
>
> | Scale | Metrics |
> |-------|---------|
> | Fraction `0.0`-`1.0` | `email_format`, `url_format`, `uuid_format`, `phone_format`, `json_parseable`, `encoding_check` |
> | Percentage `0.0`-`100.0` | `regex_match`, `date_format_consistency`, `enum_check`, `type_mismatch_check`, `column_null_percentage`, `column_uniqueness_percentage` |
>
> `allowed_values`, `forbidden_values`, `leading_trailing_whitespace` and
> `future_date_check` are on neither scale: they return a **count** of
> offending values. A `max:` on one of these is a row budget, not a share.

- **`allowed_values`**: Counts values that are *not* in the whitelist.
- **`date_format_consistency`** (Param: `format`): Checks conformance to date format spec.
- **`email_format`**: Validates email address format.
- **`encoding_check`**: Checks for Unicode replacement characters (`U+FFFD`).
- **`enum_check`** (Param: `allowed`): Checks percentage of values in allowed set.
- **`forbidden_values`**: Checks if values are in a blacklist.
- **`future_date_check`**: Counts dates in the future. This is a **count of rows, not a percentage** - `max: 5` permits five future-dated rows, whatever the table's size.
- **`json_parseable`**: Checks if strings are valid JSON.
- **`leading_trailing_whitespace`**: Checks for unstripped whitespace.
- **`numeric_precision`** (Param: `decimals`): Checks max decimal places.
- **`phone_format`**: Validates phone numbers.
- **`range_check`** (Param: `min`, `max`): Checks values are within numeric range.
- **`regex_match`** (Param: `pattern`): Checks match against regex.
- **`type_mismatch_check`**: Percentage of a String column's non-null values that look numeric (e.g. a number stored as a string). **Higher is worse — threshold it with `max:`, not `min:`.** This is the one validity percentage that runs the opposite way to its neighbours above, all of which report the share that is *valid* (on one of the two scales in the note at the top of this section). "Looks numeric" is whatever Python's `float()` accepts, which includes `inf`, `nan`, `1e5` and `1_000`. A column with no non-null values reports no result rather than `0`.
- **`url_format`**: Validates URL format.
- **`uuid_format`**: Validates UUID strings.
- **`value_range`** (Params: `min_value`, `max_value`; at least one required): Counts values outside the bounds.

## Referential integrity

Metrics for validating relationships between tables and keys.

- **`cardinality_ratio`** (Params: `column`, `parent`, `parent_column`, `ignore_nulls`): Calculates FK:PK ratio (average children per parent). Useful for monitoring relationship types (one-to-one, one-to-many) and detecting unexpected join fan-out.
- **`cardinality_match`**: Compares detected join cardinality with an expected relationship type.
- **`cardinality_violations`**: Counts keys that violate the expected relationship type.
- **`composite_key_unique`** (Param: `columns`): Checks uniqueness of composite key.
- **`foreign_key_null_rate`** (Param: `column`): Percentage of nulls in FK column.
- **`join_key_uniqueness`** (Params: `columns`, `side`, `parent`, `parent_columns`, `threshold`): Pre-join validation of key uniqueness on left, right, or both sides. Prevents unexpected join behavior by checking uniqueness ratios before join execution.
- **`join_cardinality`**: Detects whether a relationship is 1:1, 1:N, N:1, or N:M.
- **`lookup_coverage`**: Percentage of parent table values referenced by child.
- **`orphan_count`**: Count of FK values missing in parent (orphans).
- **`orphan_rows`**: Returns sample rows that are orphans (for debugging).
- **`primary_key_valid`**: Validates a set of columns forms a valid PK.
- **`referential_integrity`**: Checks FK validity (standard).
- **`referential_integrity_legacy`**: Legacy FK check implementation.
- **`referential_integrity_percentage`**: Returns percentage of violations.
- **`unique_key_check`** (Param: `columns`): Checks uniqueness of key columns.

## Table health

Metrics for schema, partitions, and freshness.

- **`business_hours_check`**: Checks timestamp alignment with business hours.
- **`column_order_check`**: Verifies strict column ordering.
- **`freshness_check`** (Param: `timestamp_col`, `max_age_seconds`): Verifies data is recent.
- **`data_age_hours`**: Reports age in hours since the newest timestamp.
- **`partition_balance`**: Checks for even distribution across partitions.
- **`schema_match`**: validates DataFrame schema against expectation.
- **`schema_drift`**: Compares current and reference schemas.
- **`timestamp_ordering`**: Verifies chronological ordering of rows.

## Advanced & stability

Metrics for statistical analysis, anomalies, and drift.

- **`correlation_bounds`**: Checks correlation between columns.
- **`column_entropy`**: Calculates Shannon entropy.
- **`column_kurtosis`**: Calculates numeric kurtosis.
- **`column_skewness`**: Calculates numeric skewness.
- **`cross_run_output_stability`**: Checks stability across runs (drift, stddev).
- **`monotonic_check`** (Param: `direction`): Checks if values are monotonic.
- **`outlier_count`** (Param: `method`, `threshold`): Counts outliers via IQR/Z-Score.
- **`percentile_bounds`**: Checks if a percentile falls within range.
- **`pearson_r`**: Calculates predictor-to-target Pearson correlation.
- **`population_stability_index`**: Measures distribution shift between two columns.
- **`ks_test`**: Calculates the two-sample Kolmogorov-Smirnov statistic.
  Requires SciPy: `python -m pip install "heldtospec[stats]"`.
- **`value_anomaly_zscore`**: Z-Score based anomaly detection.
- **`volume_anomaly`**: Compares row count with a configured baseline.
- **`zero_variance_check`**: Checks if a column is constant.

## Research & experimental

Metrics for specialized or LLM-based analysis.

- **`expr_check`** (Param: `expression`): Evaluates custom Polars expression.
- **`judge_expert_score_consistency`**: Compares judge vs. expert scores.
- **`research_source_hallucination_proxy`**: placeholder heuristic (length over 10 plus one of "Journal", "Conf", "Vol" or a digit). No LLM is involved.
- **`research_source_url_validity`**: Checks HTTP status of URLs. Opens
  connections to addresses taken from your data, so it does nothing unless
  `allow_network: true` is set. It refuses private or loopback addresses unless
  `allow_private_hosts: true`, does not follow redirects, and checks at most
  `max_urls` (100) per run. The old name `ResearchSourceUrlValidity` still
  resolves.

---

For implementation details, refer to `src/heldtospec/metrics/` and the optional
packages under `packages/`.
