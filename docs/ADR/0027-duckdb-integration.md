# ADR 0027: DuckDB Integration Strategy

**Status**: Accepted  
**Date**: 2026-01-10  
**Deciders**: A2, A3  
**Technical Story**: Add DuckDB as a supported data source for local file-based OLAP queries

## Context

Quivra currently supports:
- **File formats**: CSV, Parquet, JSON, Arrow, Excel, etc.
- **Databases**: PostgreSQL, MySQL (via connectorx), SQLite
- **Remote sources**: S3, HTTP

DuckDB is an embedded OLAP database that:
1. Reads multiple file formats (Parquet, CSV, JSON) natively
2. Provides SQL interface to local data lakes
3. Offers fast analytics on large-ish datasets (GB-scale)
4. Integrates seamlessly with Python via native library

Users increasingly use DuckDB to:
- Query local Parquet files with SQL
- Aggregate CSV files before validation
- Join data across formats without ETL
- Perform ad-hoc analytics on data lakes

Quivra should support DuckDB as both:
- **File-based database**: Read `.duckdb` files as sources
- **Query engine**: Execute SQL against virtual tables (future enhancement)

## Decision

We will implement **two-phase DuckDB support**:

### Phase 1: DuckDB File Format (v0.3.0)
**Scope**: Treat DuckDB database files as data sources

```yaml
sources:
  - name: sales_db
    path: data/sales.duckdb
    type: duckdb
    table: transactions  # Optional: specific table
    query: "SELECT * FROM sales WHERE region = 'US'"  # Optional: custom SQL
```

**Implementation**:
1. Add `duckdb>=1.0.0` to optional dependency group `quivra[duckdb]`
2. Create `src/quivra/ingest/duckdb.py` loader
3. Register `.duckdb`, `.db` extensions (with conflict resolution for SQLite)
4. Use `duckdb.sql()` to read tables into Polars DataFrames
5. Support both `table` parameter (simple) and `query` parameter (SQL)

**Polars Integration**:
DuckDB → Polars is efficient:
```python
import duckdb
df_polars = duckdb.sql("SELECT * FROM sales").pl()  # Returns Polars DataFrame
```

### Phase 2: DuckDB Query Engine (Future)
**Scope**: Use DuckDB to query files without explicit loading

```yaml
sources:
  - name: combined_data
    type: duckdb_query
    query: |
      SELECT customers.*, orders.total
      FROM 'customers.parquet' customers
      JOIN 'orders.csv' orders ON customers.id = orders.customer_id
```

**Benefits**:
- Skip ETL for cross-format joins
- Leverage DuckDB's query optimizer
- Pushdown predicates to file readers

**Deferred Rationale**: Phase 1 covers 80% of use cases. Phase 2 adds complexity:
- Requires new config schema
- Overlaps with Quivra's join capabilities
- May confuse users about Quivra vs DuckDB roles

## Consequences

### Positive
- **Industry Standard**: DuckDB is widely adopted for local analytics
- **Performance**: Faster than connectorx for local OLAP queries
- **Format Flexibility**: Users can consolidate mixed-format data into DuckDB
- **SQL Interface**: Familiar query language for data selection
- **Polars Native**: Direct DuckDB → Polars conversion

### Negative
- **Overlap with SQLite**: Both use `.db` extension (requires disambiguation)
- **Dependency Size**: DuckDB wheel is ~40MB (but optional)
- **Scope Creep**: May encourage Quivra to become a query engine
- **Version Constraints**: DuckDB API changes between versions (pinning required)

### Neutral
- **Positioning**: Quivra validates data; DuckDB transforms it. Clear separation.
- **User Education**: Users must understand when to use DuckDB vs Polars

## Alternatives Considered

### 1. Skip DuckDB, Use connectorx for Everything
**Pros**: Fewer dependencies, simpler architecture  
**Cons**: Misses DuckDB's OLAP strengths, no local file database support

**Decision**: Rejected - DuckDB fills a real gap (file-based OLAP)

### 2. Embed DuckDB as Quivra's Primary Engine
**Pros**: Unified query engine, leverages DuckDB optimizations  
**Cons**: Massive architecture change, abandons Polars benefits, high migration cost

**Decision**: Rejected - Polars is already integrated, DuckDB is complementary

### 3. Only Support DuckDB via SQL Query Mode (Phase 2)
**Pros**: More powerful, leverages DuckDB strengths  
**Cons**: Higher complexity upfront, delays simpler use cases

**Decision**: Rejected - Start simple (Phase 1), add Phase 2 if demanded

### 4. Use DuckDB Instead of Polars for All Operations
**Pros**: One engine to learn, DuckDB is feature-complete  
**Cons**: Breaks existing Polars ecosystem, confusing migration path

**Decision**: Rejected - Polars and DuckDB coexist, users choose per use case

## Implementation Details

### File Extension Disambiguation

**Challenge**: Both SQLite and DuckDB use `.db` extension.

**Solution**: Detection heuristic:
```python
def _detect_db_type(path: str) -> str:
    """Detect if .db file is SQLite or DuckDB"""
    with open(path, 'rb') as f:
        header = f.read(16)
    
    if header.startswith(b'SQLite format 3'):
        return 'sqlite'
    elif header.startswith(b'DUCK'):
        return 'duckdb'
    else:
        raise ValueError(f"Unknown .db format: {path}")
```

**Config Override**:
```yaml
sources:
  - path: data/ambiguous.db
    type: duckdb  # Explicit type bypasses detection
```

### Loader Implementation

**Location**: `src/quivra/ingest/duckdb.py`

```python
import duckdb
import polars as pl
from pathlib import Path

def load_duckdb(path: str, table: str | None = None, query: str | None = None) -> pl.DataFrame:
    """
    Load data from DuckDB database file.
    
    Args:
        path: Path to .duckdb file
        table: Table name to read (mutually exclusive with query)
        query: SQL query to execute (mutually exclusive with table)
    
    Returns:
        Polars DataFrame
    """
    if table and query:
        raise ValueError("Specify either 'table' or 'query', not both")
    
    con = duckdb.connect(path, read_only=True)
    
    if query:
        df = con.sql(query).pl()
    elif table:
        df = con.table(table).pl()
    else:
        # Default: read first table
        tables = con.execute("SHOW TABLES").fetchall()
        if not tables:
            raise ValueError(f"No tables found in {path}")
        df = con.table(tables[0][0]).pl()
    
    con.close()
    return df
```

### Config Schema

Extend `DataSource` model:

```python
class DataSource(BaseModel):
    # ... existing fields ...
    table: str | None = None  # DuckDB/SQLite table name
    query: str | None = None  # SQL query (alternative to table)
    
    @model_validator(mode='after')
    def validate_db_params(self):
        if self.table and self.query:
            raise ValueError("Specify either 'table' or 'query', not both")
        return self
```

### Testing Strategy

1. **Unit Tests**: 
   - Read DuckDB file with `table` parameter
   - Read DuckDB file with `query` parameter
   - Verify `.db` extension disambiguation
   - Test error handling (missing table, invalid query)

2. **Integration Tests**:
   - Create DuckDB with known data, validate via Quivra
   - Test cross-format join (DuckDB + CSV)
   - Performance comparison: DuckDB vs SQLite

3. **Fixtures**:
   - `tests/fixtures/sample.duckdb` with known schema
   - `tests/data/sales.duckdb` for integration tests

## Documentation Requirements

1. **CONFIG_REFERENCE.md**: Document `type: duckdb`, `table`, `query` parameters
2. **GETTING_STARTED.md**: Add DuckDB example
3. **CUSTOM_DATA_SOURCES.md**: Explain DuckDB vs SQLite choice
4. **PERFORMANCE.md**: Benchmark DuckDB query performance

### Example Documentation

**CONFIG_REFERENCE.md** section:

```markdown
### DuckDB Databases

Quivra supports DuckDB file-based databases (`.duckdb`, `.db`).

```yaml
sources:
  - name: sales
    path: data/warehouse.duckdb
    type: duckdb
    table: sales_transactions  # Read specific table
```

**SQL Queries**:

```yaml
sources:
  - name: us_sales
    path: data/warehouse.duckdb
    type: duckdb
    query: "SELECT * FROM sales WHERE region = 'US' AND amount > 100"
```

**Notes**:
- Requires `quivra[duckdb]` optional dependency: `pip install quivra[duckdb]`
- If no `table` or `query` specified, reads first table
- `.db` files are auto-detected (SQLite vs DuckDB) unless `type` is explicit
```

## Related ADRs
- [0014: Native Database Support](0014-native-database-support.md) - Database integration strategy
- [0001: Use Polars](0001-use-polars.md) - Why Polars, not DuckDB, is primary engine
- [0024: File Formats](0024-file-formats.md) - File format support strategy

## Implementation Status
- [x] `quivra[duckdb]` dependency group in pyproject.toml
- [ ] `src/quivra/ingest/duckdb.py` loader
- [ ] File type detection (SQLite vs DuckDB)
- [ ] Config model extensions (`table`, `query` fields)
- [ ] Unit tests for DuckDB loader
- [ ] Integration tests with sample .duckdb file
- [ ] Documentation in CONFIG_REFERENCE.md

## Future Considerations

### Phase 2 Triggers
If users frequently request:
1. **Cross-format joins without ETL**
2. **Complex SQL queries across multiple files**
3. **DuckDB-specific optimizations** (spatial queries, window functions)

Then implement Phase 2 (DuckDB Query Engine mode).

### Non-Goals
- DuckDB as Quivra's primary engine (Polars remains core)
- Replacing Quivra's join capabilities with DuckDB
- Supporting DuckDB extensions (spatial, httpfs) in Phase 1

### Compatibility Concerns
- **DuckDB 1.x API Stability**: Pin to `duckdb>=1.0.0,<2.0.0`
- **Polars Integration**: Use `duckdb.sql(...).pl()` (supported since DuckDB 0.8+)
- **Breaking Changes**: Monitor DuckDB release notes for API changes

## Notes

**Design Philosophy**: DuckDB is a **data source**, not a processing engine. Users pre-process data in DuckDB (SQL queries, joins), then validate results in Quivra (metrics, thresholds).

**When to Use DuckDB**:
- Multi-file joins (Parquet + CSV + JSON)
- SQL-based data selection (complex WHERE clauses)
- Aggregations before validation (daily summaries, rollups)

**When to Use Polars**:
- Single-file processing
- Lazy evaluation pipelines
- Quivra-native metrics and scopes
