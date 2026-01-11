# Plan: Implement Pattern Detection in Inference Engine (Task 19.5.7)

## Objective
Implement automatic regex pattern detection for string columns during schema inference. This allows Quivra to automatically suggest validations for common formats (UUIDs, Emails, Dates, etc.) when generating configuration from data.

## Scope
-   **File**: `src/quivra/infer/engine.py` (Integration)
-   **New File**: `src/quivra/infer/patterns.py` (Logic)
-   **Target**: String columns only.
-   **Strategy**: Heuristic-based detection of common patterns.

## Design

### 1. `src/quivra/infer/patterns.py`

Function: `detect_common_pattern(series: pl.Series) -> str | None`

**Logic:**
1.  Filter for non-null values.
2.  If empty, return None.
3.  Check against a list of pre-defined regexes for common types:
    -   **UUID**: `^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$` (case insensitive)
    -   **Email**: `^[\w\.-]+@[\w\.-]+\.\w+$` (Basic check)
    -   **ISO Date**: `^\d{4}-\d{2}-\d{2}$`
    -   **ISO Timestamp**: `^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:?\d{2})?$`
    -   **Integer String**: `^-?\d+$` (if stored as string)
    -   **Alphanumeric**: `^[a-zA-Z0-9]+$`
4.  If all (or >99%?) rows match a specific pattern, return that regex.
5.  Optimized Approach:
    -   Use `series.str.contains(pattern).all()` for fast checking in Polars.

**Prioritization:**
Check from most specific to least specific.
1.  UUID
2.  Date/Time
3.  Email
4.  Integer
5.  Alphanumeric

### 2. Integration in `SchemaInferer`
Update `infer` method in `src/quivra/infer/engine.py`:
-   Call `detect_common_pattern` if `inferred_type == "string"`.
-   Populate `pattern_regex` in `ColumnProfile`.

## Implementation Steps
1.  Create `src/quivra/infer/patterns.py`.
2.  Implement `detect_common_pattern` with unit tests.
3.  Update `src/quivra/infer/engine.py` to use it.
4.  Verify with a test case (inferring schema from a dataframe with UUIDs).

## Future Work (Out of Scope)
-   Complex regex generation (inferring `[A-Z]{3}-\d{2}` style patterns from scratch). This is Task 12.4.6.
