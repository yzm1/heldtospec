# Environment variables

This page lists the environment variables read directly by HeldToSpec. Data-source
libraries such as s3fs, gcsfs, adlfs, ConnectorX, and Polars may also read their
own provider-specific variables.

## HeldToSpec variables

<!-- The `HELDTOSPEC_FILE_CACHE_SIZE` row documents the size knob. The section
"The file cache and changed files" below documents what the cache does with
a file that changes, which is not the same thing and was not written down
anywhere. -->

| Variable | Default | Meaning |
|---|---:|---|
| `HELDTOSPEC_FILE_CACHE_SIZE` | `32` | Maximum size of file-loader LRU caches; set before starting Python. `0` disables those caches. |
| `HELDTOSPEC_SCHEMA_CACHE` | `1` | Set to `0` to disable persistent schema caching. |
| `HELDTOSPEC_INFER_SCHEMA_LENGTH` | `1000` | Rows inspected during delimited-file schema inference. |
| `HELDTOSPEC_JSON_STREAMING_THRESHOLD` | `104857600` | Local JSON size in bytes above which streaming is considered. |
| `HELDTOSPEC_JSON_STREAMING_BATCH_SIZE` | `10000` | Records accumulated per streaming JSON batch. |
| `HELDTOSPEC_MAX_REMOTE_BYTES` | unset | Byte ceiling for a single remote source. Unset means no ceiling. A value that is not a positive integer disables the check and logs a warning. |
| `HELDTOSPEC_REMOTE_TIMEOUT` | `30` | Seconds allowed for the remote pre-flight metadata call. A value that is not a positive number falls back to the default rather than disabling the deadline. |
| `HELDTOSPEC_ALLOW_HTML_SOURCE` | unset | Set to any value to permit a remote source that serves HTML where a data file was expected. See below. |
| `POLARS_MAX_THREADS` | unset | Polars thread-pool size, read by Polars at import. If set, HeldToSpec leaves it alone rather than auto-tuning it per worker. |
| `HELDTOSPEC_LOG_LEVEL` | `INFO` | HeldToSpec log level; takes precedence over `LOG_LEVEL`. |
| `HELDTOSPEC_LOG_FORMAT` | `text` | `text` or `json` log formatting. |
| `LOG_LEVEL` | `INFO` | Compatibility fallback when `HELDTOSPEC_LOG_LEVEL` is unset. |
| `XDG_CACHE_HOME` | `~/.cache` | Base directory for HeldToSpec's schema-cache directory. |
| `SHELL` | unset | Used to detect bash, zsh, or fish when a completion command does not receive `--completion-shell`. |
| `XDG_DATA_HOME` | `~/.local/share` | Base directory for the zsh completion installation path. |
| `XDG_CONFIG_HOME` | `~/.config` | Base directory for the fish completion installation path. |

## The file cache and changed files

The loader caches are keyed on the file path, so within one process a path is
read once. What that means when the file changes underneath you depends on the
format, because the loaders differ in what they cache:

| Formats | A changed file is | Why |
|---|---|---|
| `csv`, `tsv`, `jsonl`, `arrow` | **re-read** | The cached value is a Polars scan -- a plan that reads at collect time. |
| `yaml` | **re-read** | Not cached. |
| `json`, `avro`, `xlsx`, `toml`, `xml` | **served from the cache** | The cached value is the parsed data itself. |

Measured by growing a one-row file to two rows and re-reading it in the same
process.

A CLI run is a fresh process and never meets this. It reaches a library caller
validating the same path twice -- the use `LIBRARY_USAGE.md` documents -- and
anything long-running. To be certain of a re-read, call
`heldtospec.ingest.cache.clear_file_cache()` between reads, or run with
`--no-cache` / `HELDTOSPEC_FILE_CACHE_SIZE=0`.

## Log level precedence

The log level is resolved in this order, most specific first:

1. `--log-level NAME` on the command line.
2. `-q` (`ERROR`) or `-v` (`DEBUG`) on the command line.
3. `HELDTOSPEC_LOG_LEVEL` in the environment.
4. `LOG_LEVEL` in the environment.
5. `LOG_LEVEL` in a `.env` file in the working directory.
6. `INFO`.

A level named by the environment is a *default*, so a flag on the command line
always wins over it. A name that does not match a `logging` level is reported
on stderr and ignored in favour of the default rather than aborting the run.

Records emitted while HeldToSpec is still importing -- plugin registration, for
instance -- are governed by steps 3 to 6 only. Command-line flags are parsed
after those records exist, so `-q` cannot retract them; use the environment to
silence import-time logging.

## Remote source pre-flight

Before a remote source is read, HeldToSpec asks the filesystem what it holds --
one `fsspec` metadata call, uniform across `s3://`, `gs://`, `abfs://` and
`http(s)://`.

**A fetch that returns a login page is refused.** An HTTP source whose
credentials expired, or that sits behind a captive portal, answers with HTML
and a `200`. Polars reads that as CSV without complaining, producing a frame
of zero rows whose single column name is the HTML — which downstream becomes
either a green run over no data, or a `row_count` violation blaming the data
for a fetch that never happened. Only HTML and XHTML are refused, and only
where a data file was expected; `.html` and `.xml` sources are unaffected.
Servers label CSV as `text/plain` and `application/octet-stream` constantly,
so those are permitted — rejecting them would break far more working
configurations than it protects. Set `HELDTOSPEC_ALLOW_HTML_SOURCE=1` if a source
genuinely serves HTML that a plugin parses.

**`HELDTOSPEC_MAX_REMOTE_BYTES` caps a single remote object.** This is a guard
against a mistyped path, not a security boundary, and it should not be relied
on as one: the server chooses the `Content-Length` it reports, may omit it
entirely under chunked encoding, and can serve different bytes to the read
than it described to the check.

If the metadata call fails for any reason — an unreachable host, an
unsupported protocol, `fsspec` not installed — the pre-flight is skipped and
the load proceeds. The real read produces the error worth acting on, and a
guard that fails closed on its own metadata call would break working setups.

**The pre-flight itself has a deadline.** A server that accepts the connection
and then says nothing would otherwise block it forever, which would turn the
check meant to catch a bad remote source into a way to stall on one. HeldToSpec's
`--timeout` cannot help here: it is a cooperative checkpoint, reached only
once the call returns. Only HTTP is given a deadline — `s3fs` and `gcsfs`
bring their own connect and read timeouts, and overriding those would replace
a tuned default with a guess. Because fsspec's HTTP `info()` tries `HEAD` and
falls back to `GET`, the wall clock can reach twice the configured value.

A server that does not answer within the deadline is **refused**, rather than
being allowed through to the read. Every other pre-flight failure falls
through, so this exception is worth the reason: Polars reads through
`object_store`, which silently ignores unknown `storage_options` keys —
`timeout`, `connect_timeout` and an invented key all produce the same error —
so the read that would follow cannot be given a deadline of its own. Letting a
known-unresponsive server past would trade a clear failure for a hang.

A stall is distinguished from a benign failure by elapsed time, because
`fsspec` reports a timeout, a refused connection and a genuine 404 all as
`FileNotFoundError`. A refused connection returns in milliseconds; only a
server that accepted the connection and then said nothing takes the whole
deadline.

**On `s3://`, `gs://` and `abfs://` the pre-flight is skipped entirely unless
`HELDTOSPEC_MAX_REMOTE_BYTES` is set.** The other two questions it answers are
HTTP's alone — object storage does not serve login pages, and the stall
deadline is imposed only on HTTP because s3fs and gcsfs bring their own — so
with no byte ceiling configured the call can only return an answer nothing
reads. It is not free: with no credentials present it costs about 85s on
`abfs://` and 24s on `gs://`, because Azure and GCS walk their whole
credential chain before failing. A guard that added that delay before every
cloud read would be causing the problem it exists to prevent.

Streaming JSON requires `heldtospec[streaming]`. An explicit `json_prefix` also
selects streaming mode when that dependency is installed.

## Related CLI flags

| Flag | Effect |
|---|---|
| `--no-cache` | Disables file caching in the running process and sets `HELDTOSPEC_FILE_CACHE_SIZE=0` for child processes. |
| `--polars-threads N` | Sets `POLARS_MAX_THREADS=N` for the workers a parallel run spawns. On a serial run it cannot take effect and warns; set the variable in the environment instead. |
| `--streaming` | Enables HeldToSpec's streaming execution option; it does not set an environment variable. |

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

HeldToSpec does not substitute the bare shell form `$NAME`.

## Cloud credentials

HeldToSpec delegates authentication to the installed filesystem implementation.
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
from heldtospec.config import register_provider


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
- [Custom provider example](https://github.com/yzm1/heldtospec/tree/main/examples/custom_providers)
