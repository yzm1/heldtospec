import json
import logging
from typing import Any

from ..errors import _mask_credentials
from .base import OutputTarget
from .registry import register_output

logger = logging.getLogger(__name__)


@register_output("s3")
class S3Output(OutputTarget):
    """
    Write results to S3 bucket.

    Config options:
        path: S3 URI (s3://bucket/key)
        format: Output format (json, csv) - default: json
        compression: "gzip" or "none" (default: "none"). Note the object keeps
            the name you gave it - `path: s3://b/out.json` with `compression:
            gzip` writes gzip bytes to `out.json`, **not** `out.json.gz`. The
            local file plugins in `plugins.py` append `.gz` for the same
            option; renaming a key the user wrote out explicitly seemed the
            worse of the two surprises. See IC-83.
        aws_profile: AWS profile to use (optional)
        endpoint_url: Custom endpoint URL (optional)
    """

    def write(self, result: Any, config: dict[str, Any]) -> None:
        path = config.get("path")
        if not path or not path.startswith("s3://"):
            raise ValueError("S3 output requires a valid 'path' starting with s3://")

        output_format = config.get("format", "json")
        compression = config.get("compression", "none")

        # `fsspec` is a *core* dependency (see pyproject `dependencies`), so
        # guarding its import can essentially never fire. The optional one is
        # `s3fs`, which fsspec loads lazily inside `filesystem("s3")` below -
        # and that failure produced fsspec's own bare message:
        #
        #   ImportError: Install s3fs to access S3
        #
        # with no mention of the extra that provides it. The guard is on the
        # call that actually needs the optional package.
        import fsspec

        storage_options = {}
        if config.get("aws_profile"):
            storage_options["profile"] = config["aws_profile"]
        if config.get("endpoint_url"):
            storage_options["endpoint_url"] = config["endpoint_url"]

        # Serialize content
        df = result.results

        if output_format == "json":
            rows = df.to_dicts()
            # Include metadata if available (Task 21.8.3)
            if hasattr(result, "metadata") and result.metadata:
                json_data = {
                    "metadata": result.metadata,
                    "passed": getattr(result, "passed", None),
                    "violations": getattr(result, "violations", []),
                    "results": rows,
                }
            else:
                json_data = rows
            content = json.dumps(json_data, default=str, indent=2)

        elif output_format == "csv":
            content = df.write_csv()

        elif output_format == "parquet":
            # Parquet is binary, handle separately
            # Use pyarrow or polars to write to buffer
            raise NotImplementedError(
                "Parquet output to S3 not yet implemented via this plugin"
            )

        else:
            raise ValueError(f"Unsupported format for S3 output: {output_format}")

        # Write to S3
        try:
            fs = fsspec.filesystem("s3", **storage_options)
        except ImportError as e:
            raise ImportError(
                "S3 output requires 's3fs'. Install with: pip install 'quivra[s3]'"
            ) from e

        try:
            with fs.open(
                path,
                "w",
                encoding="utf-8",
                compression=compression if compression != "none" else None,
            ) as f:
                f.write(content)
            logger.info(f"Results written to {path}")
        except Exception as e:
            # Masked: `endpoint_url` is a config option here, and botocore and
            # s3fs routinely repeat the endpoint they failed against in the
            # exception text. Every other network output plugin in this package
            # masks; this one did not.
            logger.error("Failed to write results to S3: %s", _mask_credentials(str(e)))
            raise
