# Planning Doc: S3/GCS Source Plugin Example (11.5.6)

**Task**: Create example S3/GCS source plugin using fsspec
**Complexity**: Medium
**Priority**: Could
**Status**: Planning

## Overview

Create a comprehensive example showing how to implement a custom data source plugin for cloud storage (S3/GCS) using fsspec. This demonstrates the plugin system's flexibility for remote data sources.

## Goals

1. Demonstrate custom source plugin implementation
2. Show fsspec integration for S3 and GCS
3. Handle authentication (AWS credentials, GCS service accounts)
4. Support common cloud storage patterns (prefixes, wildcards)
5. Provide clear documentation and usage examples

## Non-Goals

- Production-ready cloud storage implementation (example only)
- Advanced features like retry logic, connection pooling
- Support for all cloud providers (focus on S3/GCS)

## Design

### Plugin Architecture

The plugin will leverage Quivra's source plugin system:

```python
from quivra.ingest.plugins import register_source_plugin
import fsspec
import polars as pl

@register_source_plugin("s3")
def load_s3_source(config: dict) -> pl.DataFrame:
    """Load data from S3 using fsspec."""
    # Implementation
    pass

@register_source_plugin("gcs")  
def load_gcs_source(config: dict) -> pl.DataFrame:
    """Load data from Google Cloud Storage."""
    # Implementation
    pass
```

### Configuration Format

```yaml
sources:
  - name: s3_data
    plugin: s3
    config:
      bucket: my-bucket
      key: path/to/data/*.parquet
      # Authentication via environment variables or config
      aws_access_key_id: ${AWS_ACCESS_KEY_ID}
      aws_secret_access_key: ${AWS_SECRET_ACCESS_KEY}
      region: us-east-1

  - name: gcs_data
    plugin: gcs
    config:
      bucket: my-bucket
      blob_pattern: path/to/data/*.csv
      # Uses application default credentials or service account
      project: my-project
      credentials_path: /path/to/service-account.json
```

### Implementation Plan

#### File: `examples/custom_sources/cloud.py`

```python
"""
Example: Cloud Storage Source Plugins (S3/GCS)

This example demonstrates how to create custom source plugins for loading
data from cloud storage using fsspec.

Features:
- S3 and GCS support
- Authentication handling
- Wildcard/glob pattern support
- Multiple file format support (Parquet, CSV, JSON)

Usage:
    # In your config.yaml
    sources:
      - name: cloud_data
        plugin: s3
        config:
          bucket: my-bucket
          key: data/*.parquet
          
    # Or use GCS
      - name: cloud_data
        plugin: gcs
        config:
          bucket: my-bucket
          blob_pattern: data/*.csv

Installation:
    pip install fsspec s3fs gcsfs

Authentication:
    # S3: Set AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY
    # GCS: Set GOOGLE_APPLICATION_CREDENTIALS or use service account
"""

from pathlib import Path
from typing import Any

import fsspec
import polars as pl

from quivra.ingest.plugins import register_source_plugin
from quivra.log import logger


def _load_from_fsspec(
    filesystem: fsspec.AbstractFileSystem,
    path_pattern: str,
    format_hint: str | None = None,
) -> pl.DataFrame:
    """Load data from fsspec filesystem with glob support.
    
    Args:
        filesystem: Configured fsspec filesystem
        path_pattern: Path pattern (supports wildcards)
        format_hint: Optional format override (csv, parquet, json, etc.)
    
    Returns:
        Polars DataFrame with loaded data
    """
    # Expand glob patterns
    files = filesystem.glob(path_pattern)
    
    if not files:
        raise ValueError(f"No files found matching pattern: {path_pattern}")
    
    logger.info(f"Found {len(files)} files matching {path_pattern}")
    
    # Infer format from extension if not provided
    if format_hint is None:
        format_hint = Path(files[0]).suffix.lstrip(".")
    
    # Load data based on format
    dfs = []
    for file_path in files:
        with filesystem.open(file_path, "rb") as f:
            if format_hint in ("parquet", "pq"):
                df = pl.read_parquet(f)
            elif format_hint == "csv":
                df = pl.read_csv(f)
            elif format_hint in ("json", "jsonl", "ndjson"):
                df = pl.read_json(f)
            else:
                raise ValueError(f"Unsupported format: {format_hint}")
            
            dfs.append(df)
    
    # Concatenate all files
    if len(dfs) == 1:
        return dfs[0]
    else:
        return pl.concat(dfs, how="vertical")


@register_source_plugin("s3")
def load_s3_source(config: dict[str, Any]) -> pl.DataFrame:
    """Load data from AWS S3.
    
    Config keys:
        bucket: S3 bucket name
        key: Object key or pattern (supports wildcards: *.parquet)
        format: Optional format hint (csv, parquet, json)
        aws_access_key_id: Optional (uses env var if not provided)
        aws_secret_access_key: Optional (uses env var if not provided)
        region: AWS region (default: us-east-1)
        endpoint_url: Optional custom endpoint (for MinIO, LocalStack, etc.)
    
    Example:
        config:
          bucket: my-data-bucket
          key: metrics/2024/*.parquet
          region: us-west-2
    """
    bucket = config["bucket"]
    key = config["key"]
    format_hint = config.get("format")
    
    # Build S3 filesystem
    fs_kwargs = {
        "anon": False,  # Require authentication by default
    }
    
    if "aws_access_key_id" in config:
        fs_kwargs["key"] = config["aws_access_key_id"]
    if "aws_secret_access_key" in config:
        fs_kwargs["secret"] = config["aws_secret_access_key"]
    if "region" in config:
        fs_kwargs["client_kwargs"] = {"region_name": config["region"]}
    if "endpoint_url" in config:
        if "client_kwargs" not in fs_kwargs:
            fs_kwargs["client_kwargs"] = {}
        fs_kwargs["client_kwargs"]["endpoint_url"] = config["endpoint_url"]
    
    fs = fsspec.filesystem("s3", **fs_kwargs)
    
    # Construct full S3 path
    s3_path = f"{bucket}/{key}"
    
    logger.info(f"Loading data from S3: s3://{s3_path}")
    
    return _load_from_fsspec(fs, s3_path, format_hint)


@register_source_plugin("gcs")
def load_gcs_source(config: dict[str, Any]) -> pl.DataFrame:
    """Load data from Google Cloud Storage.
    
    Config keys:
        bucket: GCS bucket name
        blob_pattern: Blob name or pattern (supports wildcards)
        format: Optional format hint (csv, parquet, json)
        project: GCP project ID
        credentials_path: Optional path to service account JSON
        token: Optional token (uses application default if not provided)
    
    Example:
        config:
          bucket: my-data-bucket
          blob_pattern: metrics/2024/*.parquet
          project: my-gcp-project
    """
    bucket = config["bucket"]
    blob_pattern = config["blob_pattern"]
    format_hint = config.get("format")
    
    # Build GCS filesystem
    fs_kwargs = {}
    
    if "project" in config:
        fs_kwargs["project"] = config["project"]
    if "credentials_path" in config:
        # Use service account credentials
        fs_kwargs["token"] = config["credentials_path"]
    if "token" in config:
        fs_kwargs["token"] = config["token"]
    
    fs = fsspec.filesystem("gcs", **fs_kwargs)
    
    # Construct full GCS path
    gcs_path = f"{bucket}/{blob_pattern}"
    
    logger.info(f"Loading data from GCS: gs://{gcs_path}")
    
    return _load_from_fsspec(fs, gcs_path, format_hint)


# Example usage
if __name__ == "__main__":
    import sys
    
    # Example S3 config
    s3_config = {
        "bucket": "my-test-bucket",
        "key": "data/*.parquet",
        "region": "us-east-1",
    }
    
    # Example GCS config
    gcs_config = {
        "bucket": "my-test-bucket",
        "blob_pattern": "data/*.csv",
        "project": "my-project",
    }
    
    print("Cloud Storage Source Plugin Examples")
    print("=" * 50)
    print()
    print("S3 Configuration:")
    print(f"  {s3_config}")
    print()
    print("GCS Configuration:")
    print(f"  {gcs_config}")
    print()
    print("Usage:")
    print("  1. Install: pip install fsspec s3fs gcsfs")
    print("  2. Set credentials via environment variables")
    print("  3. Add plugin config to your Quivra config.yaml")
    print("  4. Run: quivra -c config.yaml")
```

## Testing Strategy

1. **Unit tests**: Mock fsspec filesystem
2. **Integration tests**: Use MinIO/LocalStack for S3 testing
3. **Manual testing**: Real S3/GCS with test buckets
4. **Documentation**: Clear examples in docstrings

## Success Criteria

- [ ] S3 plugin loads Parquet, CSV, JSON from S3
- [ ] GCS plugin loads data from Google Cloud Storage
- [ ] Wildcard/glob patterns work correctly
- [ ] Authentication via env vars and config
- [ ] Clear error messages for missing credentials
- [ ] Comprehensive docstrings and examples
- [ ] Example config in file header

## Dependencies

- `fsspec`: Unified filesystem interface
- `s3fs`: S3 implementation for fsspec
- `gcsfs`: GCS implementation for fsspec

## Future Enhancements

- Azure Blob Storage support
- Retry logic and error handling
- Connection pooling
- Caching support
- Parallel file loading

## References

- [fsspec documentation](https://filesystem-spec.readthedocs.io/)
- [s3fs documentation](https://s3fs.readthedocs.io/)
- [gcsfs documentation](https://gcsfs.readthedocs.io/)
- Quivra plugin system: `src/quivra/ingest/plugins.py`
