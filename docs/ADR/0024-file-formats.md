# File Format Support Strategy

* Status: Accepted
* Deciders: A1
* Date: 2026-01-07

## Context and Problem Statement

Quivra needs to ingest data from a variety of file formats. The Polars backend provides native support for many formats, but others require optional dependencies or specialized handling. We need a clear strategy for which formats to support natively, which to support via optional extras, and how to handle format detection and loading.

## Decision Drivers

* **Zero-dependency core**: Keep the core package lightweight and fast to install
* **Polars-first**: Leverage Polars' native format support wherever possible
* **User convenience**: Support common formats without requiring users to install extras
* **Ecosystem compatibility**: Support modern data lake formats (Delta, Iceberg) for enterprise use cases
* **Clear boundaries**: Make it obvious which formats require optional dependencies

## Considered Options

1. **Support everything natively** - Include all format dependencies in core
2. **Minimal core + everything optional** - Only CSV/JSON in core, everything else optional
3. **Polars-aligned strategy** - Native support for Polars-native formats, optional for others
4. **Usage-based tiers** - Common formats native, specialized formats optional

## Decision Outcome

Chosen option: **"Polars-aligned strategy with usage-based tiers"**, because it balances dependency minimization with user convenience while staying aligned with the Polars ecosystem.

### Format Support Matrix

| Format | Native | Optional Extra | Polars Support | Rationale |
|--------|--------|----------------|----------------|-----------|
| CSV | ✅ | - | Native | Universal standard |
| JSON | ✅ | - | Native | Universal standard |
| JSONL/NDJSON | ✅ | - | Native | Common streaming format |
| Parquet | ✅ | - | Native | Modern standard, Polars-first |
| Arrow IPC/Feather | ✅ | - | Native | Polars-native, zero-copy |
| TSV | ✅ | - | Native (via CSV) | Common variant |
| YAML | ✅ | - | PyYAML (already dep) | Config/reference data |
| TOML | ✅ | - | stdlib (3.11+) | Config/reference data |
| XML | ❌ | `quivra[xml]` | lxml | Specialized, legacy |
| Excel (.xlsx, .xls) | ❌ | `quivra[excel]` | openpyxl/xlrd | Business users |
| SQLite | ✅ | - | connectorx (already dep) | Embedded DB, common |
| Delta Lake | ❌ | `quivra[delta]` | deltalake | Data lake format |
| Iceberg | ❌ | `quivra[iceberg]` | pyiceberg | Data lake format |
| Avro | ✅ | - | Native (fastavro) | Polars includes it |
| ORC | ❌ | `quivra[orc]` | pyarrow | Less common |
| Hudi | ❌ | `quivra[hudi]` | pyhudi | Less common |

### Positive Consequences

* **Fast installation**: Core installs in seconds without compiling C extensions for specialized formats
* **Clear documentation**: Users know immediately which formats "just work" vs require extras
* **Polars alignment**: We stay close to Polars' native capabilities, reducing maintenance burden
* **Enterprise-ready**: Optional extras support data lake formats without bloating core
* **Future-proof**: Easy to add new formats as Polars adds native support

### Negative Consequences

* **Extra installation step**: Users working with Excel/Delta must install extras
* **Documentation overhead**: Must clearly document the extras system
* **Dependency complexity**: Multiple optional extras to maintain and test

## Implementation Details

### Format Detection

File formats are detected using a combination of:
1. **File extension**: `.csv`, `.json`, `.parquet`, etc.
2. **MIME type**: For HTTP/S3 sources with ambiguous extensions
3. **Magic bytes**: Fallback for extensionless files (Parquet, Arrow IPC)
4. **Explicit config**: Users can override via `format: parquet` in YAML

### Loader Registry

Loaders are registered via a plugin system:
```python
from quivra.ingest import register_loader

@register_loader(['.csv', '.tsv'])
def load_csv(path: str, **kwargs) -> pl.DataFrame:
    return pl.read_csv(path, **kwargs)
```

Optional loaders (Excel, Delta, etc.) are registered lazily when the extra is installed.

### Error Handling

When a file requires an optional extra:
```
Error: Excel format requires optional dependencies
  → Install with: pip install quivra[excel]
  → Or install all extras: pip install quivra[all]
```

## Related ADRs

* [ADR-0004: Native Parquet Support](0004-native-parquet-support.md)
* [ADR-0005: Remote URL Support](0005-remote-url-support.md)
* [ADR-0015: Plugin Architecture](0015-plugin-architecture.md)

## Future Considerations

* **Auto-detection improvements**: Use file content analysis for better detection
* **Streaming support**: Large file handling with chunked/streaming loaders
* **Custom format plugins**: Third-party format support via entry points
* **Format conversion**: Built-in `quivra convert` command for format migration
