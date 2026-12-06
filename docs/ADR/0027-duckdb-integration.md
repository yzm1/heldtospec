# ADR 0027: DuckDB integration strategy

**Status**: Accepted (implemented; aligned 2026-08-25)
**Date**: 2026-01-10  
**Deciders**: maintainer  
**Technical Story**: Add DuckDB as a supported local file-based data source

## Context

DuckDB is an embedded OLAP database used for local analytics. HeldToSpec already
uses Polars as its evaluation engine, but users also need to validate tables or
queries stored in DuckDB database files without exporting them first.

DuckDB belongs at HeldToSpec's data-source boundary. It does not replace Polars as
the metric engine and HeldToSpec does not expose a second, general-purpose query
planner.

## Decision

Support local `.duckdb` and `.db` database files through the normal
`FileSource` shape. DuckDB remains an optional dependency installed with
`heldtospec[duckdb]`.

```yaml
sources:
  - name: sales_db
    files:
      - alias: sales
        path: data/sales.duckdb
        table: transactions
```

`query` may be used instead of `table`:

```yaml
sources:
  - name: us_sales
    files:
      - alias: sales
        path: data/sales.duckdb
        query: SELECT * FROM sales WHERE region = 'US'
```

If neither is provided, HeldToSpec reads the first table returned by DuckDB. A
configuration that supplies both is rejected by the loader.

### File extension disambiguation

Both SQLite and DuckDB commonly use `.db`. HeldToSpec reads the first 16 bytes and
uses the database header to select the correct source plugin:

- SQLite begins with `SQLite format 3`.
- DuckDB stores `DUCK` at byte offset 8 after its checksum.
- An unrecognized header is rejected as an unknown database format.

The unambiguous `.sqlite` and `.sqlite3` extensions route directly to SQLite;
`.duckdb` routes directly to DuckDB. There is no `type:` override in the
current `FileSource` schema.

### Loader contract

`src/heldtospec/ingest/duckdb.py`:

1. verifies that the local file exists;
2. imports DuckDB and reports the `heldtospec[duckdb]` installation instruction
   when it is unavailable;
3. validates that `table` and `query` are mutually exclusive;
4. opens the database read-only;
5. converts the query result to Polars and returns a `LazyFrame`; and
6. closes the DuckDB connection on every path.

Table names supplied through configuration must be plain identifiers,
optionally schema-qualified. A deliberately authored `query` remains the
escape hatch for quoted identifiers and complex SQL.

## Consequences

### Positive

- DuckDB data can be validated without an intermediate export.
- SQL projection and filtering happen before HeldToSpec evaluates metrics.
- The dependency is paid only by users who install the DuckDB extra.
- `.db` files behave consistently for both SQLite and DuckDB callers.

### Negative

- Header inspection is required for ambiguous `.db` paths.
- The DuckDB wheel increases an environment's size.
- Query text is trusted configuration and must be reviewed like other SQL.

## Alternatives considered

### Use ConnectorX for DuckDB

Rejected. The direct DuckDB Python API provides the supported read-only
connection and Polars conversion path for local DuckDB files.

### Replace Polars with DuckDB

Rejected. DuckDB is a source adapter; Polars remains HeldToSpec's evaluation
engine.

### Add a `duckdb_query` source type

Deferred. Cross-file DuckDB queries would require a new configuration model
and lifecycle rules. The implemented file-source integration covers database
tables and queries without introducing that second source shape.

## Verification

The test suite creates real SQLite and DuckDB files with both `.db` and
unambiguous extensions. It covers header detection, public `load_source()`
routing, table and query reads, unknown headers, missing dependencies, invalid
queries, and SQL identifier validation.

## Related ADRs

- [0014: Native Database Support](0014-native-database-support.md)
- [0001: Use Polars](0001-use-polars.md)
- [0024: File Formats](0024-file-formats.md)

## Future considerations

Consider a separate DuckDB query-source mode only if cross-format SQL queries
cannot be expressed safely and unambiguously through existing sources and joins.
