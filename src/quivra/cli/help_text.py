# src/quivra/cli/help_text.py

from __future__ import annotations

DESCRIPTION = "Run data quality analysis pipelines with Quivra."


EPILOG = """Examples:

Run a pipeline:
  quivra -c config.yaml

Merge configs (later files override earlier ones):
  quivra -c base.yaml -c overrides.yaml

Validate config only (no execution):
  quivra -c config.yaml --validate

List built-in metrics:
  quivra --list-metrics

Write JSON output:
  quivra -c config.yaml --format json --out results.json

Disable file caching:
  quivra -c config.yaml --no-cache
"""


HELP_CONFIG = "Path to a YAML config file. Repeat to merge multiple configs in order."
HELP_OUT = "Output file path (defaults to stdout when omitted)."
HELP_FORMAT = "Output format (default: markdown). Parquet requires --out."
HELP_VALIDATE = "Validate config and exit without running the pipeline."
HELP_NO_CACHE = "Disable file caching (equivalent to setting QUIVRA_FILE_CACHE_SIZE=0)."
HELP_LIST_METRICS = "List all registered metrics and exit."
HELP_BUILD_CONFIG = "Interactive builder (planned; currently unavailable)."
