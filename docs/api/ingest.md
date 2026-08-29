# Ingestion API Reference

Data loading and preprocessing for various file formats and databases.

## Ingest Utilities

::: lydite.ingest.utils
    options:
      show_source: false

## File Format Loaders

### CSV

::: lydite.ingest.csv
    options:
      show_source: false

### TSV

::: lydite.ingest.tsv
    options:
      show_source: false

### Parquet

::: lydite.ingest.parquet
    options:
      show_source: false

### JSON/JSONL

::: lydite.ingest.json
    options:
      show_source: false

## Database Loaders

::: lydite.ingest.db
    options:
      show_source: false

::: lydite.ingest.duckdb
    options:
      show_source: false

::: lydite.ingest.sqlite
    options:
      show_source: false

## Cloud & Remote Sources

Remote sources (S3, HTTP, etc.) are handled via `fsspec` integration in the base loaders.

## Caching

::: lydite.ingest.cache
    options:
      show_source: false

## See Also

- [Custom Data Sources](../CUSTOM_DATA_SOURCES.md) - Implementing custom loaders
- [Performance](../PERFORMANCE.md) - Optimization tips for large datasets
