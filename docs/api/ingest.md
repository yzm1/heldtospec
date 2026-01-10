# Ingestion API Reference

Data loading and preprocessing for various file formats and databases.

## Ingest Utilities

::: quivra.ingest.utils
    options:
      show_source: false

## File Format Loaders

### CSV

::: quivra.ingest.csv
    options:
      show_source: false

### TSV

::: quivra.ingest.tsv
    options:
      show_source: false

### Parquet

::: quivra.ingest.parquet
    options:
      show_source: false

### JSON/JSONL

::: quivra.ingest.json
    options:
      show_source: false

## Database Loaders

::: quivra.ingest.db
    options:
      show_source: false

::: quivra.ingest.duckdb
    options:
      show_source: false

::: quivra.ingest.sqlite
    options:
      show_source: false

## Cloud & Remote Sources

Remote sources (S3, HTTP, etc.) are handled via `fsspec` integration in the base loaders.

## Caching

::: quivra.ingest.cache
    options:
      show_source: false

## See Also

- [Custom Data Sources](../CUSTOM_DATA_SOURCES.md) - Implementing custom loaders
- [Performance](../PERFORMANCE.md) - Optimization tips for large datasets
