# Storage Protocols & Cloud Integration

Quivra leverages Polars' native engine for high-performance I/O. Polars supports reading from and writing to various cloud storage providers efficiently, often utilizing the Rust `object_store` crate or `fsspec` bridges.

This document outlines how to configure Quivra to interact with S3, Google Cloud Storage, Azure Blob Storage, and HTTP(S) endpoints.

## Overview

Most ingest and output operations in Quivra accept URIs. When a cloud URI is detected (e.g., `s3://bucket/data.parquet`), Quivra passes the configuration to the underlying engine.

Authentication and configuration can be handled in two primary ways:
1.  **Environment Variables**: Standard provider-specific environment variables.
2.  **Configuration Config**: Passing `storage_options` in your Quivra dataset configuration.

## Amazon S3 (`s3://`)

Quivra supports AWS S3 and S3-compatible storage (like MinIO).

### Authentication Methods

**1. Environment Variables (Recommended)**

Polars automatically detects standard AWS environment variables:

```bash
export AWS_ACCESS_KEY_ID=AKIA...
export AWS_SECRET_ACCESS_KEY=...
export AWS_REGION=us-east-1
export AWS_SESSION_TOKEN=... (optional)
```

**2. AWS Profile**

You can specify a profile from your `~/.aws/credentials` file:

```bash
export AWS_PROFILE=my-profile
```

**3. Quivra Configuration (`storage_options`)**

You can explicitly pass credentials in your Quivra YAML config (though environment variables are more secure):

```yaml
datasets:
  my_s3_data:
    source: "s3://my-bucket/path/to/data/*.parquet"
    format: parquet
    storage_options:
      aws_access_key_id: "${AWS_ACCESS_KEY_ID}"
      aws_secret_access_key: "${AWS_SECRET_ACCESS_KEY}"
      region_name: "us-east-1"
```

### S3-Compatible Storage (MinIO)

For MinIO or other S3-compatible layers, you must provide the endpoint URL:

```yaml
datasets:
  minio_data:
    source: "s3://my-local-bucket/data.csv"
    format: csv
    storage_options:
      endpoint_url: "http://localhost:9000"
      aws_access_key_id: "minioadmin"
      aws_secret_access_key: "minioadmin"
      allow_http: "true"
```

## Google Cloud Storage (`gs://` or `gcs://`)

### Authentication Methods

**1. Application Default Credentials (ADC) (Recommended)**

The standard way to authenticate is by pointing the `GOOGLE_APPLICATION_CREDENTIALS` environment variable to your service account JSON key file:

```bash
export GOOGLE_APPLICATION_CREDENTIALS="/path/to/service-account-key.json"
```

Polars will automatically pick this up.

**2. Quivra Configuration**

You can pass specific options if needed, though ADC is preferred for logic separation.

```yaml
datasets:
  gcs_data:
    source: "gs://my-gcs-bucket/data.parquet"
    format: parquet
    # Usually no storage_options needed if env var is set
```

## Azure Blob Storage (`abfs://` or `az://`)

### Authentication Methods

**1. Connection String**

Set the `AZURE_STORAGE_CONNECTION_STRING` environment variable.

**2. Storage Account Key**

Set `AZURE_STORAGE_ACCOUNT_NAME` and `AZURE_STORAGE_ACCOUNT_KEY`.

**3. Managed Identity (Azure VM/AKS)**

If running efficiently within Azure, Managed Identity is often supported automatically without explicit keys.

**4. Quivra Configuration**

```yaml
datasets:
  azure_data:
    source: "abfs://container@account.dfs.core.windows.net/path/data.parquet"
    format: parquet
    storage_options:
      azure_storage_account_name: "myaccount"
      azure_storage_account_key: "${AZURE_KEY}"
```

## HTTP / HTTPS (`http://`, `https://`)

Quivra can read files directly from web servers. This is useful for public datasets or simple file hosting.

```yaml
datasets:
  web_data:
    source: "https://example.com/datasets/sales_2024.csv"
    format: csv
```

**Note**: HTTP sources often do not support globbing or directory scanning. You usually need to point to a specific file.

## Troubleshooting

### Common Errors

1.  **Permission Denied (403)**:
    *   Check your environment variables are exported (`printenv | grep AWS`).
    *   Verify the IAM user/role has `s3:GetObject` (and `s3:ListBucket` if using globs).

2.  **No Such Bucket/Key (404)**:
    *   Verify the URI path.
    *   Check if the region is correct (S3 buckets are region-specific).

3.  **Protocol Not Found**:
    *   Ensure required optional dependencies are installed.
        *   For S3: `pip install quivra[s3]`
        *   For GCS: `pip install quivra[gcs]`
        *   For Azure: `pip install quivra[azure]`
        *   For all: `pip install quivra[cloud]`
    *   Native Polars often uses `object_store`, but legacy paths or specific filesystem operations might rely on `fsspec` implementations provided by these packages.

### Debugging

Use `QUIVRA_LOG_LEVEL=DEBUG` to see more verbose output regarding file discovery.

```bash
QUIVRA_LOG_LEVEL=DEBUG quivra -c my_config.yaml --validate
```
