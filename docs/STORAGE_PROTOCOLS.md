# Storage protocols and Cloud sources

HeldToSpec accepts local paths and the remote URI schemes `s3://`, `gs://`,
`abfs://`, `http://`, and `https://` in a file source's `path` field. Install
the matching optional dependency for object storage:

```bash
python -m pip install "heldtospec[s3]"     # Amazon S3 and S3-compatible storage
python -m pip install "heldtospec[gcs]"    # Google Cloud Storage
python -m pip install "heldtospec[azure]"  # Azure Blob / Data Lake Storage
# or all three
python -m pip install "heldtospec[cloud]"
```

## Configuration shape

Remote files use the same `sources[].files[]` structure as local files:

```yaml
sources:
  - name: remote_sales
    files:
      - alias: sales
        path: "s3://my-bucket/path/to/sales.parquet"

validate:
  - name: sales_checks
    dataset: remote_sales
    scope: table
    checks: [row_count]
```

HeldToSpec's file-source schema does not accept inline `storage_options` or
credentials. Configure authentication through the provider's standard
environment variables or credential files.

## Amazon S3 (`s3://`)

The underlying storage clients recognize standard AWS configuration, including
environment variables and shared profiles:

```bash
export AWS_ACCESS_KEY_ID=...
export AWS_SECRET_ACCESS_KEY=...
export AWS_DEFAULT_REGION=us-east-1
# Optional for temporary credentials:
export AWS_SESSION_TOKEN=...
```

Alternatively, set `AWS_PROFILE` to a profile in the usual AWS credentials
files. The configured identity needs `s3:GetObject`; globbed paths may also
need bucket-list permission.

## Google Cloud storage (`gs://`)

Use the canonical `gs://bucket/key` form and configure Application Default
Credentials, for example:

```bash
export GOOGLE_APPLICATION_CREDENTIALS=/path/to/service-account.json
```

```yaml
sources:
  - name: gcs_data
    files:
      - alias: data
        path: "gs://my-gcs-bucket/data.parquet"
```

## Azure (`abfs://`)

Configure Azure credentials using the normal Azure environment variables, such
as `AZURE_STORAGE_CONNECTION_STRING` or the storage account name and key:

```bash
export AZURE_STORAGE_ACCOUNT_NAME=...
export AZURE_STORAGE_ACCOUNT_KEY=...
```

```yaml
sources:
  - name: azure_data
    files:
      - alias: data
        path: "abfs://container@account.dfs.core.windows.net/path/data.parquet"
```

## HTTP and HTTPS

HTTP(S) sources should point to a concrete file with a supported extension.
Query parameters are preserved. CSV, Parquet, JSON, and the other registered
loaders use the same source definition:

```yaml
sources:
  - name: public_data
    files:
      - alias: sales
        path: "https://example.com/datasets/sales.csv?version=2"
```

Remote JSON is downloaded and parsed eagerly. Prefer a lazy-friendly format
such as CSV or Parquet for large remote datasets.

## Troubleshooting

Run with debug logging to see protocol and ingest details:

```bash
HELDTOSPEC_LOG_LEVEL=DEBUG heldtospec -c config.yaml
```

Typical failures are missing optional dependencies, invalid credentials, a
wrong bucket/region, or insufficient object-read/list permissions. HeldToSpec adds
provider-specific hints to common protocol errors.
