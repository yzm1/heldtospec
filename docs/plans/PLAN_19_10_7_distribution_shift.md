# Plan: Implement Distribution Shift Metrics (Task 19.10.7)

## Objective
Implement statistical metrics for detecting distribution shift (drift) between two data series:
1.  **PSI (Population Stability Index)**: Measures change in distribution of a variable over time.
2.  **KS Test (Kolmogorov-Smirnov)**: Measures the distance between cumulative distribution functions.

## Scope
-   **File**: `src/quivra/metrics/stats.py`
-   **Target**: Numerical data (and Categorical for PSI).
-   **Usage**: Comparison of two columns (e.g., `current_score` vs `baseline_score`).

## Design

### 1. PSI Implementation (`psi`)
Population Stability Index matches the distribution of a variable in a "target" dataset against a "reference" dataset.

**Algorithm:**
1.  Bin the reference data (deciles usually).
2.  Apply same bins to target data.
3.  Calculate % of population in each bin for both.
4.  `PSI = Sum( (Actual% - Expected%) * ln(Actual% / Expected%) )`
5.  Handling Zeros: Add epsilon to avoid `ln(0)` or division by zero.

### 2. KS Test Implementation (`ks_test`)
Comparison of two continuous distributions.

**Algorithm:**
1.  Sort both series.
2.  Compute CDF (Cumulative Distribution Function) for both.
3.  Find maximum vertical distance between CDFs.
4.  Result is the D-statistic (0.0 to 1.0).

### 3. Integration
-   Add functions to `stats.py`.
-   Register them with Quivra registry (if possible).
-   Note: These require *two* inputs. Quivra's standard metric interface is `func(df) -> Result`.
-   We will implement these as "Cross Column" metrics where the user specifies `col_a` and `col_b`.
    -   Example config: `distribution_shift(target="salary_2024", reference="salary_2023")`.

### 4. Dependencies
-   **Polars**: Core computation.
-   **Numpy/Scipy**: Optional?
    -   Prefer pure Polars/Python to avoid heavy dependencies if possible.
    -   PSI is easy in pure Polars.
    -   KS Test might need `scipy.stats.ks_2samp` for p-values, but we can compute D-stat manually or just use Scipy if available (Quivra has `quivra-ml` for heavy stuff, but `stats.py` is core).
    -   **Decision**: Implement pure Polars version of PSI. Use `scipy` if installed for KS, or a simplified pure version. Use `scipy` as optional dependency.

## Implementation Steps
1.  Update `src/quivra/metrics/stats.py`:
    -   Add `calculate_psi(actual: pl.Series, expected: pl.Series, buckets: int = 10) -> float`.
    -   Add `calculate_ks_statistic(a: pl.Series, b: pl.Series) -> float`.
2.  Register metrics wrapper:
    -   `psi_metric`: Accepts column names for `actual` and `expected`.
    -   `ks_metric`: Accepts column names.
3.  Unit Tests: `tests/unit/metrics/test_stats_drift.py`.

