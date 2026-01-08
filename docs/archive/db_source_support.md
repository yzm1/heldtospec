# Plan: Database Source Support (Tasks 1.3.5 - 1.3.7)

**Status**: Draft
**Owner**: A1
**Date**: 2026-01-03

## Objective
Enable Quivra to ingest data directly from SQL databases using `connectorx` (via Polars). This involves creating a new ingestion module, updating the configuration model to support database connection strings, and implementing validation logic.

## Scope
- **1.3.5**: Create `src/quivra/ingest/db_source.py`.
- **1.3.6**: Update `FileSource` model (likely renaming or extending) to support `db` connection strings.
- **1.3.7**: Implement connection string parsing and validation.

## Design

### 1. Configuration Model Changes (`src/quivra/config.py`)

Currently, `AnalysisTask` uses `FileSource`. We need to support either a file path or a database connection.

**Option A: Extend `FileSource`**
Add an optional `db_url` and `query` field.
```python
class DataSource(BaseModel):
    path: Optional[str] = None
    db_url: Optional[str] = None
    query: Optional[str] = None
    # ... other fields like format, compression
```
*Pros*: minimal change.
*Cons*: `path` vs `db_url` mutual exclusivity needs validation.

**Option B: Union Type**
```python
class FileSource(BaseModel):
    path: str
    ...

class DbSource(BaseModel):
    db_url: str
    query: str
    ...

class AnalysisTask(BaseModel):
    source: Union[FileSource, DbSource]
```
*Pros*: Cleaner types.
*Cons*: YAML parsing might be trickier for users (need to distinguish).

**Decision**: **Option A (Extend)** is simpler for the current YAML structure where `source` is a dictionary. We can use Pydantic's `model_validator` to ensure mutual exclusivity.

We will rename `FileSource` to `DataSource` (with an alias `FileSource` for backward compatibility if needed, or just keep the name `FileSource` but add fields - though `DataSource` is better).
Actually, looking at `src/quivra/config.py`, let's see what it looks like now.

### 2. Ingestion Module (`src/quivra/ingest/db_source.py`)

This module will handle the actual data loading.

```python
import polars as pl
from typing import Optional

def read_sql(connection_uri: str, query: str) -> pl.DataFrame:
    """
    Read data from a SQL database using Polars and connectorx.
    """
    # Validation of URI scheme (postgres://, mysql://, etc.)
    # Error handling for connection failures
    try:
        return pl.read_database_uri(query=query, uri=connection_uri)
    except Exception as e:
        # Wrap in Quivra error
        raise DataIngestError(f"Database ingestion failed: {e}")
```

### 3. Integration (`src/quivra/ingest/core.py`)

The main `load_data` function needs to route to `read_sql` if `db_url` is present.

```python
def load_data(source_config: DataSource) -> pl.DataFrame:
    if source_config.db_url:
        return read_sql(source_config.db_url, source_config.query)
    elif source_config.path:
        return load_file(...)
```

## Revised Implementation Steps (Refining existing code)

The codebase already contains `src/quivra/ingest/db.py` and `DatabaseSource` in `config.py`. The remaining work is primarily validation and robustness (Task 1.3.7).

1.  **Enhance `src/quivra/ingest/db.py`**:
    - Implement `_validate_db_uri(uri: str)` to check for supported schemes (`postgres`, `mysql`, `sqlite`, etc.).
    - Update `_read_database` to call validation.
    - Add error handling for missing `connectorx` dependency (Polars raises `ImportError` if the engine is missing).

2.  **Testing**:
    - Add unit tests for `_validate_db_uri` (valid/invalid schemes).
    - Add unit test for missing dependency (mocking `import connectorx` failure if possible, or just `pl.read_database_uri` raising ImportError).

## Risks & Mitigations
- **Dependency**: `connectorx` must be installed. It's in `quivra[db]`. We should check for it at runtime and raise a helpful error if missing.
- **Security**: Connection strings in YAML. We already support env var substitution (`${DB_PASSWORD}`), so this is mitigated.

## Verification
- Run `pytest tests/unit/test_ingest_db.py`
