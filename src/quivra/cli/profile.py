import argparse
import sys
from pathlib import Path

import polars as pl
from rich.console import Console

from quivra.cli.profile_renderer import render_profile
from quivra.profile.core import profile_table


def register_profile_commands(subparsers):
    parser = subparsers.add_parser("profile", help="Profile a dataset")
    parser.add_argument("path", help="Path to the dataset")
    parser.add_argument(
        "--minimal", action="store_true", help="Skip expensive statistics"
    )
    parser.add_argument(
        "--format",
        choices=["console", "json"],
        default="console",
        help="Output format",
    )


def handle_profile_command(args):
    console = Console()
    path = Path(args.path)

    try:
        # Load dataset (simple detection)
        suffix = path.suffix.lower()
        if suffix == ".csv":
            df = pl.read_csv(path)
        elif suffix == ".parquet":
            df = pl.read_parquet(path)
        elif suffix == ".json":
            df = pl.read_json(path)
        else:
            # Try parquet default
            try:
                df = pl.read_parquet(path)
            except Exception:
                try:
                    df = pl.read_csv(path)
                except Exception as e:
                    raise ValueError(f"Could not determine format for {path}") from e

        with console.status("[bold green]Profiling data..."):
            profile = profile_table(df, name=path.name, minimal=args.minimal)

        render_profile(profile, console, output_format=args.format)

    except Exception as e:
        console.print(f"[bold red]Error:[/bold red] {e}")
        sys.exit(1)
