# Ingestion API reference

Data loading and preprocessing for various file formats and databases.

## Ingest utilities

::: heldtospec.ingest.utils
    options:
      show_source: false

## File format loaders

### CSV

::: heldtospec.ingest.csv
    options:
      show_source: false

### TSV

::: heldtospec.ingest.tsv
    options:
      show_source: false

### Parquet

::: heldtospec.ingest.parquet
    options:
      show_source: false

### JSON/JSONL

::: heldtospec.ingest.json
    options:
      show_source: false

## Database loaders

::: heldtospec.ingest.db
    options:
      show_source: false

::: heldtospec.ingest.duckdb
    options:
      show_source: false

::: heldtospec.ingest.sqlite
    options:
      show_source: false

## Cloud & remote sources

Remote sources (S3, HTTP, etc.) are handled via `fsspec` integration in the base loaders.

## Caching

::: heldtospec.ingest.cache
    options:
      show_source: false

## See also

- [Custom Data Sources](../CUSTOM_DATA_SOURCES.md) - Implementing custom loaders
- [Performance](../PERFORMANCE.md) - Optimization tips for large datasets
