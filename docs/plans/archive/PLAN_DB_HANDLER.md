# Plan: Database Connection Handler (Task 1.3.4)

**Status**: Draft
**Owner**: A2
**Related Task**: 1.3.4

## Goal
Enable Quivra to ingest data directly from SQL databases (PostgreSQL, MySQL, SQLite, etc.) using Polars' `read_database` (powered by `connectorx` or `adbc`).

## Current State
- `quivra[db]` extra added with `connectorx`.
- `README.md` mentions DB support via connection strings.
- `ingest.py` currently assumes file paths or remote URLs.

## Architecture

### 1. Configuration Model (`src/quivra/config.py`)
We need to extend the `DataSourceDefinition` to support database queries.

**Option A: Extend `FileSource`**
Add `query` and `connection_uri` fields to `FileSource`.
*Pros*: Simpler config structure.
*Cons*: `FileSource` name becomes misleading. `path` becomes ambiguous.

**Option B: Union Type (Preferred)**
Create a `DatabaseSource` model and allow `files` list to contain `FileSource | DatabaseSource`.
*Note*: The `files` key in `DataSourceDefinition` might need renaming to `inputs` or similar, but for backward compatibility, we can keep `files` and allow polymorphic types if Pydantic supports it easily, or add a `databases` list.

**Proposed Config Structure:**
```yaml
data_sources:
  - name: sales_data
    inputs:  # Rename 'files' to 'inputs' or support both
      - type: file
        alias: local_csv
        path: data.csv
      - type: database
        alias: db_users
        connection_uri: "postgresql://user:pass@host/db"
        query: "SELECT * FROM users"
```

### 2. Ingestion Logic (`src/quivra/ingest.py`)
- Add `_read_database(connection_uri, query)` function.
- Update `load_file` (rename to `load_source`?) to dispatch based on source type.
- Use `pl.read_database_uri` (eager) or `pl.read_database` (lazy if supported by engine, usually eager for connectorx).
    - *Note*: Polars `read_database` is typically eager. We might need to wrap it in `lazy()` immediately.

### 3. Security
- **Environment Variables**: Connection URIs often contain secrets.
- We must ensure `RootConfig` supports env var substitution (Task 2.1.1) so users can do:
  `connection_uri: "${DB_CONNECTION_STRING}"`

## Implementation Steps

1.  **Config Update**:
    - Define `DatabaseSource` Pydantic model.
    - Update `DataSourceDefinition` to accept `List[Union[FileSource, DatabaseSource]]`.
2.  **Ingest Update**:
    - Implement `_read_database`.
    - Refactor `load_file` to `load_input` (keeping alias `load_file` for compat if needed).
3.  **Testing**:
    - Unit tests with mocked `read_database`.
    - Integration tests using SQLite (no extra infra needed).

## Risks
- `connectorx` dependency size.
- Eager loading of large DB tables (memory usage). We should advise users to write specific queries (LIMIT, WHERE).

## Dependencies
- Task 2.1.1 (Env Var Substitution) is critical for secure DB usage.
