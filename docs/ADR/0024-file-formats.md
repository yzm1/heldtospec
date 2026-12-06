# File format support strategy

* Status: Accepted
* Deciders: maintainer
* Date: 2026-01-07

## Context and problem statement

HeldToSpec needs to ingest data from a variety of file formats. The Polars backend provides native support for many formats, but others require optional dependencies or specialized handling. We need a clear strategy for which formats to support natively, which to support via optional extras, and how to handle format detection and loading.

## Decision drivers

* **Lean core**: Keep specialized format dependencies out of the base install
* **Polars-first**: Leverage Polars' native format support wherever possible
* **User convenience**: Support common formats without requiring users to install extras
* **Ecosystem compatibility**: Support modern data lake formats (Delta, Iceberg) for enterprise use cases
* **Clear boundaries**: Make it obvious which formats require optional dependencies

## Considered options

1. **Support everything natively** - Include all format dependencies in core
2. **Minimal core + everything optional** - Only CSV/JSON in core, everything else optional
3. **Polars-aligned strategy** - Native support for Polars-native formats, optional for others
4. **Usage-based tiers** - Common formats native, specialized formats optional

## Decision outcome

Chosen option: **"Polars-aligned strategy with usage-based tiers"**, because it balances dependency minimization with user convenience while staying aligned with the Polars ecosystem.

### Format support matrix

| Format | Base install | Optional extra | Implementation | Status |
|--------|--------------|----------------|----------------|--------|
| CSV | ✅ | - | Polars lazy scan | Supported |
| JSON | ✅ | `heldtospec[streaming]` for large JSON streaming | JSON/fsspec eager read; ijson for optional streaming | Supported |
| JSONL/NDJSON | ✅ | - | Polars lazy scan | Supported |
| Parquet | ✅ | - | Polars lazy scan | Supported |
| Arrow IPC/Feather | ✅ | - | Polars lazy scan | Supported |
| TSV | ✅ | - | Polars CSV reader | Supported |
| YAML | ✅ | - | PyYAML/fsspec eager read | Supported |
| TOML | ✅ | - | `tomllib`, or core `tomli` dependency on Python 3.10 | Supported |
| XML | - | `heldtospec[xml]` | lxml | Supported with extra |
| Excel (.xlsx, .xls) | - | `heldtospec[excel]` | Polars Excel reader | Supported with extra |
| SQLite | ✅ | `heldtospec[db]` enables ConnectorX | `sqlite3` fallback | Supported |
| DuckDB | - | `heldtospec[duckdb]` | DuckDB Python API | Supported with extra |
| Delta Lake | - | `heldtospec[delta]` | Polars/deltalake lazy scan | Supported with extra |
| Iceberg | - | `heldtospec[iceberg]` | Polars/PyIceberg lazy scan | Supported with extra |
| Avro | ✅ | - | Polars/PyArrow eager read | Supported |
| ORC | - | - | - | Not implemented |
| Hudi | - | - | - | Not implemented |

### Positive consequences

* **Focused installation**: Specialized format dependencies are installed only when needed
* **Clear documentation**: Users know immediately which formats "just work" vs require extras
* **Polars alignment**: We stay close to Polars' native capabilities, reducing maintenance burden
* **Enterprise-ready**: Optional extras support data lake formats without bloating core
* **Extensible**: Add new formats as Polars adds native support

### Negative consequences

* **Extra installation step**: Users working with Excel/Delta must install extras
* **Documentation overhead**: Must document the extras system
* **Dependency complexity**: Multiple optional extras to maintain and test

## Implementation details

### Format detection

File formats are selected by the normalized path extension: `.csv`, `.json`,
`.parquet`, and so on. A `.db` path is the one content-based exception: HeldToSpec
checks the database header to distinguish SQLite from DuckDB. The current
`FileSource` schema has no MIME-type detection, general magic-byte fallback,
or `format:` override, so HeldToSpec does not accept extensionless paths as file
sources.

### Loader registry

Loaders are registered via a plugin system:
```python
from heldtospec.ingest import register_loader


@register_loader([".csv", ".tsv"])
def load_delimited(path: str) -> pl.LazyFrame:
    return pl.scan_csv(path, separator="\t" if path.endswith(".tsv") else ",")
```

The registry guarantees a `LazyFrame` return. Format-specific loaders may
accept additional keyword arguments such as `columns`, `xpath`, `table`, or
`query`. Optional loaders are registered with the core; attempting to use one
without its dependency produces an installation error naming the required
extra.

### Error handling

When a file requires an optional extra:
```
Error: Excel format requires optional dependencies
  → Install with: pip install heldtospec[excel]
  → Or install all extras: pip install heldtospec[all]
```

## Related ADRs

* [ADR-0004: Native Parquet Support](0004-native-parquet-support.md)
* [ADR-0005: Remote URL Support](0005-remote-url-support.md)
* [ADR-0015: Plugin Architecture](0015-plugin-architecture.md)

## Future considerations

* **Auto-detection improvements**: Use file content analysis for better detection
* **Streaming support**: Large file handling with chunked/streaming loaders
* **Custom format plugins**: Third-party format support via entry points
* **Format conversion**: Built-in `heldtospec convert` command for format migration
