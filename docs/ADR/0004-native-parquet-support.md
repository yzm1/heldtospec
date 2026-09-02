# 4. Native Parquet Support

Date: 2024-05-22

## Status

Accepted

## Context

CSV files are common but inefficient for large datasets and do not preserve data types reliably. Polars, the underlying engine for HeldToSpec, has excellent support for Parquet, a columnar storage format.

## Decision

We will add native support for Parquet files in the `ingest` module. This will be exposed via the `files` configuration, likely auto-detected by file extension or explicit type declaration. We will use Polars' `scan_parquet` for lazy loading.

## Consequences

### Positive
- Significantly faster data loading for large datasets.
- Preserves data types (schema), reducing the need for manual type casting in configs.
- Enables efficient column pruning (projection pushdown).

### Negative
- Adds a dependency on `pyarrow` (via Polars).
- Requires testing for Parquet-specific edge cases.

## References

- Roadmap v1.0, Phase 1.1
