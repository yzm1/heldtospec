import argparse
import sys
from pathlib import Path

import polars as pl
from rich.console import Console

from quivra.cli.diff_renderer import render_diff
from quivra.diff.models import DiffResult
from quivra.diff.schema import compare_schemas
from quivra.diff.stats import compare_stats


def register_diff_commands(subparsers):
    parser = subparsers.add_parser("diff", help="Compare two datasets")
    parser.add_argument("old", help="Path to the original dataset")
    parser.add_argument("new", help="Path to the new dataset")
    parser.add_argument(
        "--schema-only", action="store_true", help="Only compare schemas (faster)"
    )
    parser.add_argument(
        "--format",
        choices=["console", "json"],
        default="console",
        help="Output format",
    )


def handle_diff_command(args):
    console = Console()

    old_path = args.old
    new_path = args.new

    try:
        # Load datasets
        # We can use quivra.ingest.load_file if available, or just pl.read_...
        # Since load_file is internal/helper, let's try to use it if it handles format detection
        # But load_file might need a FileSource object.
        # Let's just use polars auto-detection for now or simple extension check

        df_old = _load_dataset(old_path)
        df_new = _load_dataset(new_path)

        # Compare Schema
        schema_diff = compare_schemas(df_old, df_new)

        # Compare Stats
        stats_diff = None
        if not args.schema_only:
            with console.status("[bold green]Calculating statistics..."):
                stats_diff = compare_stats(df_old, df_new)

        result = DiffResult(
            dataset_name=f"{Path(old_path).name} vs {Path(new_path).name}",
            schema_diff=schema_diff,
            stats_diff=stats_diff,
        )

        render_diff(result, console, output_format=args.format)

    except Exception as e:
        console.print(f"[bold red]Error:[/bold red] {e}")
        sys.exit(1)


def _load_dataset(path_str: str) -> pl.DataFrame:
    # Simple loader wrapper
    path = Path(path_str)
    suffix = path.suffix.lower()

    if suffix == ".csv":
        return pl.read_csv(path)
    elif suffix == ".parquet":
        return pl.read_parquet(path)
    elif suffix == ".json":
        return pl.read_json(path)
    else:
        # Try parquet as default or fail
        try:
            return pl.read_parquet(path)
        except Exception:
            try:
                return pl.read_csv(path)
            except Exception as e:
                raise ValueError(f"Could not determine format for {path}") from e
