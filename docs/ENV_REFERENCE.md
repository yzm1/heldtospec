# Environment Variables Reference

This document provides a comprehensive reference for all environment variables that affect Quivra's behavior.

---

## Quivra Core Variables

These are environment variables directly used by Quivra.

### File & Schema Caching

| Variable | Default | Type | Description |
|----------|---------|------|-------------|
| `QUIVRA_FILE_CACHE_SIZE` | `32` | Integer | Maximum number of file entries to cache in LRU cache. Set to `0` to disable caching entirely. |
| `QUIVRA_SCHEMA_CACHE` | `1` | `0` or `1` | Enable (`1`) or disable (`0`) persistent schema caching to disk. |
| `QUIVRA_INFER_SCHEMA_LENGTH` | `1000` | Integer | Number of rows to sample when inferring schema for CSV files. |

**CLI Override:** `--no-cache` sets `QUIVRA_FILE_CACHE_SIZE=0`

---

### Streaming JSON (ijson)

| Variable | Default | Type | Description |
|----------|---------|------|-------------|
| `QUIVRA_JSON_STREAMING_THRESHOLD` | `104857600` (100MB) | Integer (bytes) | File size threshold above which JSON files automatically use streaming mode (requires `ijson`). |
| `QUIVRA_JSON_STREAMING_BATCH_SIZE` | `10000` | Integer | Number of items to accumulate per batch when streaming large JSON files. |

**Install:** `pip install quivra[streaming]`

---

### Execution Mode

| Variable | Default | Type | Description |
|----------|---------|------|-------------|
| `QUIVRA_STREAMING` | (not set) | `0` or `1` | Enable streaming execution mode for Polars (reduces memory for large datasets). |

**CLI Override:** `--streaming` enables this mode.

---

## Polars Variables

These are environment variables consumed by the [Polars](https://pola.rs/) library that Quivra uses for data processing.

| Variable | Default | Type | Description |
|----------|---------|------|-------------|
| `POLARS_MAX_THREADS` | CPU count | Integer | Maximum threads for Polars query execution. Reduce when using parallel workers to avoid over-subscription. |
| `POLARS_VERBOSE` | `0` | `0` or `1` | Enable verbose query logging from Polars. |
| `POLARS_FMT_TABLE_CELL_LIST_LEN` | `3` | Integer | Maximum list elements to display when printing DataFrames. |

**CLI Override:** `--polars-threads <n>` sets `POLARS_MAX_THREADS`

---

## Cloud & Remote Sources

Quivra uses [fsspec](https://filesystem-spec.readthedocs.io/) for remote file access. Authentication is handled through standard cloud provider environment variables.

### AWS S3

| Variable | Description |
|----------|-------------|
| `AWS_ACCESS_KEY_ID` | AWS access key for S3 authentication. |
| `AWS_SECRET_ACCESS_KEY` | AWS secret key for S3 authentication. |
| `AWS_DEFAULT_REGION` | Default AWS region (e.g., `us-east-1`). |
| `AWS_PROFILE` | Named profile from `~/.aws/credentials`. |

### Azure Blob Storage

| Variable | Description |
|----------|-------------|
| `AZURE_STORAGE_ACCOUNT_NAME` | Azure storage account name. |
| `AZURE_STORAGE_ACCOUNT_KEY` | Azure storage account key. |
| `AZURE_STORAGE_CONNECTION_STRING` | Full connection string (alternative to above). |

### Google Cloud Storage

| Variable | Description |
|----------|-------------|
| `GOOGLE_APPLICATION_CREDENTIALS` | Path to service account JSON key file. |
| `GCLOUD_PROJECT` | GCP project ID. |

---

## Database Connections

Database credentials should **never** be hardcoded in configuration files. Use environment variable substitution in your YAML configs:

```yaml
datasets:
  - name: production_data
    files:
      - alias: db
        connection_uri: "postgresql://${DB_USER}:${DB_PASSWORD}@${DB_HOST}:5432/mydb"
        query: "SELECT * FROM users"
```

Common database variables (user-defined):

| Variable | Example | Description |
|----------|---------|-------------|
| `DB_HOST` | `localhost` | Database hostname |
| `DB_USER` | `readonly` | Database username |
| `DB_PASSWORD` | `secret123` | Database password |
| `DB_NAME` | `analytics` | Database name |

---

## Standard System Variables

These standard variables may affect Quivra behavior:

| Variable | Description |
|----------|-------------|
| `XDG_CACHE_HOME` | Base directory for cache files (default: `~/.cache`). Schema cache stored at `$XDG_CACHE_HOME/quivra/`. |
| `IJSON_BACKEND` | Force specific ijson backend (`yajl2_c`, `yajl2_cffi`, `python`). |

---

## CLI Arguments That Set Environment Variables

Several CLI flags modify environment variables at runtime:

| CLI Flag | Environment Variable | Value Set |
|----------|---------------------|-----------|
| `--no-cache` | `QUIVRA_FILE_CACHE_SIZE` | `0` |
| `--polars-threads <n>` | `POLARS_MAX_THREADS` | `<n>` |
| `--streaming` | (internal flag) | Enables Polars streaming mode |

---

## Configuration File Substitution

Quivra supports `${VAR}` and `$VAR` syntax in YAML configuration files for environment variable substitution:

```yaml
datasets:
  - name: sales
    files:
      - alias: data
        path: "s3://${S3_BUCKET}/data/sales.parquet"
```

If a referenced variable is not set, Quivra will raise a `ConfigError` by default.

---

## Recommended Production Settings

For production deployments, consider these settings:

```bash
# Limit Polars threads on shared systems
export POLARS_MAX_THREADS=4

# Disable caching for memory-constrained environments
export QUIVRA_FILE_CACHE_SIZE=0

# Enable streaming for large datasets
export QUIVRA_STREAMING=1

# Increase streaming batch size for better throughput
export QUIVRA_JSON_STREAMING_BATCH_SIZE=50000
```

---

## Extensible Configuration Providers

Quivra's configuration resolution is **extensible**. By default, `${VAR_NAME}` placeholders
in YAML configs are resolved from environment variables. However, you can register custom
providers to resolve configuration from other sources:

- **HashiCorp Vault**
- **AWS Secrets Manager**
- **Azure Key Vault**
- **Custom secret stores**

### Example: Custom Provider

```python
from quivra.config import ConfigProvider, register_provider

class VaultProvider:
    @property
    def name(self) -> str:
        return "vault"
    
    def get(self, key: str) -> str | None:
        # Only handle VAULT_* prefixed keys
        if key.startswith("VAULT_"):
            return vault_client.read_secret(key[6:])
        return None
    
    def supports(self, key: str) -> bool:
        return key.startswith("VAULT_")

# Register with high priority (checked before env vars)
register_provider(VaultProvider(), priority=10)
```

Providers are checked in priority order (highest first). The first provider that
returns a non-None value wins.

---

## See Also

- [CLI Reference](CLI.md) - Complete CLI argument documentation
- [Performance Guide](PERFORMANCE.md) - Performance tuning tips
- [Configuration Reference](CONFIG_REFERENCE.md) - YAML configuration options
- [Custom Providers Example](../examples/custom_providers/) - Full provider examples
