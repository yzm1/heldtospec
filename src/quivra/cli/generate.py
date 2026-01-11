import argparse
from pathlib import Path

import polars as pl

from quivra.config.loader import ConfigLoader
from quivra.errors import ConfigError
from quivra.generate.generators import DataGenerator
from quivra.generate.planner import GenerationPlanner


def register_generate_commands(subparsers):
    parser = subparsers.add_parser("generate", help="Generate synthetic test data")
    parser.add_argument(
        "-c", "--config", required=True, help="Path to config file(s)", nargs="+"
    )
    parser.add_argument("-o", "--output", help="Output directory or file")
    parser.add_argument(
        "--rows",
        default="100",
        help="Number of rows (int or dataset:count,dataset:count)",
    )
    parser.add_argument("--seed", type=int, help="Random seed")
    parser.add_argument(
        "--format",
        choices=["csv", "parquet", "json"],
        default="parquet",
        help="Output format",
    )
    parser.add_argument(
        "--preview", action="store_true", help="Preview data without writing"
    )


def handle_generate_command(args):
    config_paths = [Path(p) for p in args.config]
    loader = ConfigLoader()
    try:
        config = loader.load_configs(config_paths)
    except ConfigError as e:
        print(f"Error loading config: {e}")
        return

    # Parse rows argument
    row_counts = {}
    if ":" in args.rows:
        parts = args.rows.split(",")
        for part in parts:
            if ":" in part:
                ds, count = part.split(":")
                row_counts[ds] = int(count)
    else:
        # Apply to all datasets if simple int
        count = int(args.rows)
        for ds in config.data_sources:
            row_counts[ds.name] = count

    planner = GenerationPlanner(config)
    plan = planner.plan(row_counts, seed=args.seed)

    generator = DataGenerator(plan)
    dfs = generator.generate()

    if args.preview:
        for name, df in dfs.items():
            print(f"\n--- {name} ({df.height} rows) ---")
            print(df.head())
        return

    # Output
    output_path = Path(args.output) if args.output else Path("generated_data")

    if len(dfs) == 1 and output_path.suffix:
        # Single file output
        name, df = list(dfs.items())[0]
        _write_df(df, output_path, args.format)
        print(f"Generated {name} to {output_path}")
    else:
        # Directory output
        output_path.mkdir(parents=True, exist_ok=True)
        for name, df in dfs.items():
            file_path = output_path / f"{name}.{args.format}"
            _write_df(df, file_path, args.format)
            print(f"Generated {name} to {file_path}")


def _write_df(df: pl.DataFrame, path: Path, fmt: str):
    if fmt == "csv":
        df.lazy().sink_csv(path)
    elif fmt == "parquet":
        df.lazy().sink_parquet(path)
    elif fmt == "json":
        df.write_json(path)
