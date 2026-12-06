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
    # S3 and GCS paths in your config
    sources:
      - name: s3_data
        files:
          - alias: events
            path: s3://my-bucket/data/*.parquet
      - name: gcs_data
        files:
          - alias: events
            path: gs://my-bucket/data/*.csv

    validate:
      - name: validate_s3_data
        dataset: s3_data
        scope: table
        checks:
          - row_count
      - name: validate_gcs_data
        dataset: gcs_data
        scope: table
        checks:
          - row_count

Installation:
    pip install fsspec s3fs gcsfs

Authentication:
    # S3: Set AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY
    # GCS: Set GOOGLE_APPLICATION_CREDENTIALS or use service account
"""

from pathlib import Path
from typing import cast

import polars as pl

try:
    import fsspec
except ImportError as exc:
    raise ImportError(
        "fsspec is required for cloud storage plugins. "
        "Install with: pip install fsspec s3fs gcsfs"
    ) from exc

from heldtospec.config import DataSourceDefinition, FileSource
from heldtospec.ingest.registry import register_source
from heldtospec.log import logger


def _load_from_fsspec(
    filesystem: fsspec.AbstractFileSystem,
    path_pattern: str,
    format_hint: str | None = None,
) -> pl.LazyFrame:
    """Load data from fsspec filesystem with glob support.

    Args:
        filesystem: Configured fsspec filesystem
        path_pattern: Path pattern (supports wildcards)
        format_hint: Optional format override (csv, parquet, json, etc.)

    Returns:
        Polars LazyFrame with loaded data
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
        logger.debug(f"Loading file: {file_path}")
        with filesystem.open(file_path, "rb") as f:
            if format_hint in ("parquet", "pq"):
                df = pl.read_parquet(f).lazy()
            elif format_hint == "csv":
                df = pl.read_csv(f).lazy()
            elif format_hint in ("json", "jsonl", "ndjson"):
                df = pl.read_json(f).lazy()
            else:
                raise ValueError(f"Unsupported format: {format_hint}")

            dfs.append(df)

    # Concatenate all files
    if len(dfs) == 1:
        return dfs[0]
    else:
        return pl.concat(dfs, how="vertical")


@register_source
class S3Plugin:
    """Plugin for loading data from AWS S3.

    Handles paths starting with 's3://' or 's3a://'.
    Supports glob patterns and multiple file formats.

    Authentication via environment variables:
    - AWS_ACCESS_KEY_ID
    - AWS_SECRET_ACCESS_KEY
    - AWS_DEFAULT_REGION (optional, default: us-east-1)
    """

    def can_handle(self, source: DataSourceDefinition) -> bool:
        """Check if this plugin can handle the given source."""
        if not isinstance(source, FileSource):
            return False
        path_str = str(source.path).lower()
        return path_str.startswith("s3://") or path_str.startswith("s3a://")

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        """Load data from S3."""
        source = cast(FileSource, source)
        path_str = str(source.path)

        # Extract bucket and key from path
        if path_str.startswith("s3a://"):
            path_str = path_str.replace("s3a://", "s3://")

        if not path_str.startswith("s3://"):
            raise ValueError(f"Invalid S3 path: {path_str}")

        # Remove s3:// prefix for fsspec
        s3_path = path_str[5:]  # Strip "s3://"

        # Build S3 filesystem with credentials from environment
        try:
            fs = fsspec.filesystem("s3")
        except Exception as e:
            raise RuntimeError(
                f"Failed to create S3 filesystem: {e}. "
                "Ensure s3fs is installed: pip install s3fs"
            ) from e

        # Load data using common helper
        logger.info(f"Loading S3 data from {path_str}")
        return _load_from_fsspec(fs, s3_path)


@register_source
class GCSPlugin:
    """Plugin for loading data from Google Cloud Storage.

    Handles paths starting with 'gs://'.
    Supports glob patterns and multiple file formats.

    Authentication via:
    - GOOGLE_APPLICATION_CREDENTIALS environment variable
    - Default service account (if running on GCP)
    """

    def can_handle(self, source: DataSourceDefinition) -> bool:
        """Check if this plugin can handle the given source."""
        if not isinstance(source, FileSource):
            return False
        return str(source.path).lower().startswith("gs://")

    def load(self, source: DataSourceDefinition) -> pl.LazyFrame:
        """Load data from GCS."""
        source = cast(FileSource, source)
        path_str = str(source.path)

        if not path_str.startswith("gs://"):
            raise ValueError(f"Invalid GCS path: {path_str}")

        # Remove gs:// prefix for fsspec
        gcs_path = path_str[5:]  # Strip "gs://"

        # Build GCS filesystem
        try:
            fs = fsspec.filesystem("gcs")
        except Exception as e:
            raise RuntimeError(
                f"Failed to create GCS filesystem: {e}. "
                "Ensure gcsfs is installed: pip install gcsfs"
            ) from e

        # Load data using common helper
        logger.info(f"Loading GCS data from {path_str}")
        return _load_from_fsspec(fs, gcs_path)


if __name__ == "__main__":
    print("Cloud Storage Plugins")
    print("=" * 50)
    print()
    print("Example Configuration:")
    print("-" * 50)
    print("""
sources:
  - name: s3_data
    files:
      - alias: events
        path: s3://my-bucket/data/2024/*.parquet
  - name: gcs_data
    files:
      - alias: events
        path: gs://my-bucket/data/*.csv

validate:
  - name: validate_s3_data
    dataset: s3_data
    scope: table
    checks:
      - row_count

  - name: validate_gcs_data
    dataset: gcs_data
    scope: table
    checks:
      - row_count
""")
    print()
    print("Usage:")
    print("  1. Install dependencies: pip install fsspec s3fs gcsfs")
    print("  2. Set authentication:")
    print("     - S3: export AWS_ACCESS_KEY_ID=... AWS_SECRET_ACCESS_KEY=...")
    print("     - GCS: export GOOGLE_APPLICATION_CREDENTIALS=path/to/key.json")
    print("  3. Import in your config or code:")
    print("     from examples.custom_sources import cloud")
    print("  4. Use s3:// or gs:// paths in your dataset configs")
    print()
    print("Features:")
    print("  - Wildcard support: *.parquet, data/2024-*/*.csv")
    print("  - Auto format detection from file extension")
    print("  - Multi-file concatenation")
    print("  - Seamless integration with HeldToSpec pipeline")
