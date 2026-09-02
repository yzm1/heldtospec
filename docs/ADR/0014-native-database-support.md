# 14. Native Database Support

Date: 2024-05-22

## Status

Accepted

## Context

Ingesting data directly from SQL databases is a common requirement. Users often have data in PostgreSQL, MySQL, or other SQL-compliant databases and need to run quality checks without exporting to CSV first.

## Decision

We will support native database ingestion using Polars' `read_database_uri` function, which leverages `connectorx` for high-performance data loading.

1.  **Configuration**: We will extend `DataSourceDefinition` to accept a `DatabaseSource` type, containing a `connection_uri` and a SQL `query`.
2.  **Dependencies**: `connectorx` will be an optional dependency, installable via `pip install 'heldtospec[db]'`.
3.  **Execution**: Since `connectorx` loads data eagerly, we will immediately convert the result to a `LazyFrame` to maintain compatibility with the rest of the pipeline's lazy evaluation model.

## Consequences

### Positive
- Direct integration with SQL databases.
- High-performance data loading via `connectorx`.
- No need for intermediate file exports.

### Negative
- Data loading is eager (memory constrained) until converted to LazyFrame.
- Adds an optional dependency that users must manage.

## References

- Roadmap v1.0, Phase 1.3
- PLAN_DB_HANDLER.md
