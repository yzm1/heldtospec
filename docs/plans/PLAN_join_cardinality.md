# Plan: Join Cardinality Metrics

**Status**: Draft
**Owner**: A2
**Related Task**: 13.2

## Problem Statement

When validating relationships between tables (datasets), simpler referential integrity checks (orphans) are not enough. We need to verify the *nature* of the relationship—specifically the cardinality (1:1, 1:N, N:1, N:M).

This is critical for ensuring data model assumptions hold true. For example:
- An `orders` table should have a Many-to-One relationship with `customers`.
- A `user_profiles` table should have a One-to-One relationship with `users`.

## Proposed Metrics

We will implement three new metrics in `src/metrics/cross_table.py`.

### 1. `join_cardinality`

**Description**: Detects the actual cardinality between the current (child) table and a referenced (parent) table.

**Parameters**:
- `column`: FK column in child table.
- `parent`: Alias of parent table.
- `parent_column`: PK column in parent table.

**Logic**:
1. Check uniqueness of `column` in child table `df`.
   - `child_unique = df.select(column).n_unique() == df.select(column).count()`? No, we need to handle nulls.
   - `child_is_unique`: Are there any duplicate non-null values in `column`?
2. Check uniqueness of `parent_column` in parent table `ref_df`.
   - `parent_is_unique`: Are there any duplicate non-null values in `parent_column`?
3. Determine cardinality string (Child:Parent):
   - `True` : `True`  -> `"one_to_one"`
   - `False`: `True`  -> `"many_to_one"` (Standard FK relationship)
   - `True` : `False` -> `"one_to_many"` (Ambiguous join)
   - `False`: `False` -> `"many_to_many"`

**Returns**:
- `value`: None (informational metric) or maybe 1.0?
- `details`: `{"cardinality": "many_to_one", "child_unique": False, "parent_unique": True}`

*Note*: Since `MetricResult` usually expects a numeric value, valid/invalid state is better handled by `cardinality_match`. For `join_cardinality`, we might return 1.0 and put the string in details/metadata.

### 2. `cardinality_match`

**Description**: Verifies if the actual cardinality matches the expected cardinality.

**Parameters**:
- `column`, `parent`, `parent_column` (same as above).
- `expected`: Enum string (`"one_to_one"`, `"many_to_one"`, `"one_to_many"`, `"many_to_many"`).

**Returns**:
- `value`: 1.0 if match, 0.0 if mismatch.
- `details`: `{"actual": "...", "expected": "...", ...}`

### 3. `cardinality_violations`

**Description**: Returns the specific keys that violate the expected cardinality.

**Parameters**:
- `column`, `parent`, `parent_column`.
- `expected`: The expected cardinality constraint.
- `sample_size`: Max number of violating keys to return (default 10).

**Logic**:
- If `expected` implies Child should be unique (Only 1:1 or 1:N), but it isn't:
  - Find keys in Child `column` with count > 1.
- If `expected` implies Parent should be unique (Only 1:1 or N:1), but it isn't:
  - Find keys in Parent `parent_column` with count > 1.

**Returns**:
- `value`: Count of violating keys.
- `details`: `{"violations": [list of keys], "violation_type": "child_duplicates"}`

## Implementation Details

### Efficient Uniqueness Check
Using Polars:
```python
is_unique = df.select(pl.col(col).is_unique().all()).collect().item()
```
Or for finding duplicates:
```python
duplicates = df.filter(pl.col(col).is_duplicated())
```

### Reference Injection
The evaluator already supports injecting `references`. We will use this mechanism.

## Test Plan

### Unit/Integration Tests (`tests/metrics/test_cardinality.py`)
1. **Setup**: Create `child` and `parent` LazyFrames with known data.
   - Case 1: 1:1 (Unique IDs in both)
   - Case 2: N:1 (Duplicates in child, Unique in parent)
   - Case 3: 1:N (Unique in child, Duplicates in parent)
   - Case 4: N:M (Duplicates in both)
2. **Test `join_cardinality`**: Verify correct string is returned for each case.
3. **Test `cardinality_match`**: Verify 1.0/0.0 based on expectation.
4. **Test `cardinality_violations`**: Verify correct duplicated keys are returned.

### Config
Update `src/metrics/cross_table.py` with `@register` decorators.

