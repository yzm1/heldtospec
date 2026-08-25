# Environment Variables

This page lists the environment variables read directly by Quivra. Data-source
libraries such as s3fs, gcsfs, adlfs, ConnectorX, and Polars may also read their
own provider-specific variables.

## Quivra variables

| Variable | Default | Meaning |
|---|---:|---|
| `QUIVRA_FILE_CACHE_SIZE` | `32` | Maximum size of file-loader LRU caches; set before starting Python. `0` disables those caches. |
| `QUIVRA_SCHEMA_CACHE` | `1` | Set to `0` to disable persistent schema caching. |
| `QUIVRA_INFER_SCHEMA_LENGTH` | `1000` | Rows inspected during delimited-file schema inference. |
| `QUIVRA_JSON_STREAMING_THRESHOLD` | `104857600` | Local JSON size in bytes above which streaming is considered. |
| `QUIVRA_JSON_STREAMING_BATCH_SIZE` | `10000` | Records accumulated per streaming JSON batch. |
| `QUIVRA_LOG_LEVEL` | `INFO` | Quivra log level; takes precedence over `LOG_LEVEL`. |
| `QUIVRA_LOG_FORMAT` | `text` | `text` or `json` log formatting. |
| `LOG_LEVEL` | `INFO` | Compatibility fallback when `QUIVRA_LOG_LEVEL` is unset. |
| `XDG_CACHE_HOME` | `~/.cache` | Base directory for Quivra's schema-cache directory. |
| `SHELL` | unset | Used to detect bash, zsh, or fish when a completion command does not receive `--completion-shell`. |
| `XDG_DATA_HOME` | `~/.local/share` | Base directory for the zsh completion installation path. |
| `XDG_CONFIG_HOME` | `~/.config` | Base directory for the fish completion installation path. |

Streaming JSON requires `quivra[streaming]`. An explicit `json_prefix` also
selects streaming mode when that dependency is installed.

## Related CLI flags

| Flag | Effect |
|---|---|
| `--no-cache` | Disables file caching in the running process and sets `QUIVRA_FILE_CACHE_SIZE=0` for child processes. |
| `--polars-threads N` | Sets `POLARS_MAX_THREADS=N` for the run. |
| `--streaming` | Enables Quivra's streaming execution option; it does not set an environment variable. |

When configuring Polars without the CLI, set `POLARS_MAX_THREADS` before
starting Python.

## Configuration substitution

String values and mapping keys in YAML support two placeholder forms:

- `${NAME}`: required; raises `ConfigError` when unresolved
- `${NAME:-default}`: uses `default` when the value is unset or empty

Substitution is performed after YAML parsing, so a resolved value remains one
scalar value and cannot introduce new YAML keys or list items.

```yaml
sources:
  - name: sales
    files:
      - alias: data
        path: "s3://${S3_BUCKET}/data/${SALES_FILE:-sales.parquet}"

validate:
  - name: sales_quality
    dataset: sales
    scope: table
    checks: [row_count]
```

The bare shell form `$NAME` is not substituted.

## Cloud credentials

Quivra delegates authentication to the installed filesystem implementation.
Common environment-based credentials include:

| Backend | Common variables |
|---|---|
| Amazon S3 | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_DEFAULT_REGION`, `AWS_PROFILE` |
| Google Cloud Storage | `GOOGLE_APPLICATION_CREDENTIALS`, `GCLOUD_PROJECT` |
| Azure storage | `AZURE_STORAGE_ACCOUNT_NAME`, `AZURE_STORAGE_ACCOUNT_KEY`, `AZURE_STORAGE_CONNECTION_STRING` |

The corresponding SDK or fsspec backend determines exact precedence and other
supported credential mechanisms. Prefer workload identities or a secret store
over credentials committed to YAML.

Database connection variables are user-defined and work through normal config
substitution:

```yaml
sources:
  - name: production_data
    files:
      - alias: db
        connection_uri: "postgresql://${DB_USER}:${DB_PASSWORD}@${DB_HOST}:5432/${DB_NAME}"
        query: "SELECT * FROM users"
```

## Custom configuration providers

`ConfigProvider` implementations can resolve the same `${NAME}` placeholders
from another store. Providers are checked by descending priority, with the
environment provider as the default fallback.

```python
from quivra.config import register_provider


class VaultProvider:
    @property
    def name(self) -> str:
        return "vault"

    def supports(self, key: str) -> bool:
        return key.startswith("VAULT_")

    def get(self, key: str) -> str | None:
        return vault_client.read_secret(key.removeprefix("VAULT_"))


register_provider(VaultProvider(), priority=10)
```

Providers must expose a non-empty `name` and callable `supports(key)` and
`get(key)` methods. The first supporting provider that returns a non-`None`
value wins.

## See also

- [CLI Reference](CLI.md)
- [Debugging](DEBUGGING.md)
- [Storage Protocols](STORAGE_PROTOCOLS.md)
- [Custom provider example](https://github.com/yzm1/quivra/tree/main/examples/custom_providers)
