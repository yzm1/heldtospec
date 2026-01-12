# Plan: Stats Metrics Package Split (Phase 12.3)

## 1. Objective
Separate advanced statistical metrics and heavy dependencies (specifically `scipy`) from the core `quivra` package into a new optional package `quivra-stats`. This reduces the install footprint for users who only need basic validation (SQL/Regex/Simple Stats).

## 2. Scope

### 2.1 Package Name
`quivra-stats`

### 2.2 Namespace
`quivra_stats` (registered as plugin or optional dependency)

### 2.3 Dependencies
*   **Core**: `numpy`, `polars` (already present).
*   **New Package**: `scipy` (moved from core).

## 3. Metrics Analysis

### 3.1 Move to `quivra-stats`
These metrics require `scipy` or represent advanced statistical concepts (hypothesis testing, drift detection).
*   **`KSTest`** (`ks_test`): Explicitly requires `scipy.stats`.
*   **`PopulationStabilityIndex`** (`population_stability_index`): Complex drift detection logic. While currently implemented with `numpy`, it fits the "advanced statistics" profile and belongs with other drift metrics.

### 3.2 Retain in Core
These metrics are implemented efficiently using native Polars expressions and do not require heavy dependencies.
*   `ZeroVarianceCheck` (`zero_variance_check`)
*   `outlier_count` (uses `iqr` or `zscore` via Polars expressions)
*   `percentile_bounds`
*   `correlation_bounds` (`pl.corr`)
*   `column_skewness` (`pl.col().skew()`)
*   `column_kurtosis` (`pl.col().kurtosis()`)
*   `column_entropy` (implemented with `math` and Polars aggregations)

## 4. Implementation Steps

### 4.1 Package Structure
Create the following directory structure:
```
packages/quivra-stats/
├── pyproject.toml
├── README.md
├── src/
│   └── quivra_stats/
│       ├── __init__.py
│       └── metrics.py
└── tests/
    └── test_stats_metrics.py
```

### 4.2 Migration Strategy
1.  **Extract**: Move `KSTest` and `PopulationStabilityIndex` from `src/metrics/stats.py` to `packages/quivra-stats/src/quivra_stats/metrics.py`.
2.  **Clean Core**:
    *   Remove `from scipy import stats` from `src/metrics/stats.py`.
    *   Move the remaining core stats (skewness, kurtosis, etc.) to `src/metrics/basic_stats.py` or keep in `src/metrics/stats.py` (renaming to `src/metrics/distribution.py` is recommended for clarity).
3.  **Update Config**: Modify `pyproject.toml` in root:
    *   Move `scipy` from `dependencies` to `[project.optional-dependencies]`.
4.  **Registration**: 
    *   `quivra-stats` will expose a `register_metrics()` entry point or simply register on import.

### 4.3 Testing
*   Ensure `tests/metrics/test_metrics_stats.py` is split.
*   Core tests must pass without `scipy` installed.
*   `quivra-stats` tests must pass with `scipy` installed.

## 5. Future Scope (Advanced Stats)
Once the package is established, the following can be added:
*   Shapiro-Wilk Test (Normality)
*   Anderson-Darling Test
*   Chi-Square Test
*   Distribution Fitting
