from __future__ import annotations

import argparse
from pathlib import Path
from typing import TYPE_CHECKING

import polars as pl

from heldtospec.config.loader import ConfigLoader
from heldtospec.errors import ConfigError, ExitCode
from heldtospec.generate.generators import DataGenerator
from heldtospec.generate.planner import GenerationPlanner

if TYPE_CHECKING:
    from argparse import Namespace


def register_generate_commands(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser(
        "generate",
        help="Generate synthetic test data",
        description="Generate synthetic data that satisfies a config's own checks, so a pipeline can be exercised without real data. Column types, bounds and uniqueness are inferred from the metrics and thresholds the config declares.",
    )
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


def handle_generate_command(args: Namespace) -> int:
    """Generate synthetic data. Returns an exit code.

    This returned None on a config error while `main.py` called `sys.exit(0)`,
    so a config that failed to load reported success. `--rows` was parsed with
    bare `int()` and `split(":")`, so `--rows abc` and `--rows d:1:2` produced
    raw ValueError tracebacks. And a `--rows` entry naming a dataset that is
    not in the config was silently dropped: no data, no message, exit 0.

    Generation itself was likewise unguarded, so a column asking for more
    unique values than its `allowed_values` set holds ended the run with a
    `ValueError` traceback rather than the one-line message every other
    failure in this function prints.
    """
    config_paths = [Path(p) for p in args.config]
    loader = ConfigLoader()
    try:
        config = loader.load_configs(config_paths)
    except ConfigError as e:
        print(f"Error loading config: {e}")
        return ExitCode.CONFIG_ERROR

    known = {ds.name for ds in config.data_sources}
    try:
        row_counts = _parse_row_counts(args.rows, known)
    except ValueError as e:
        print(f"Error: {e}")
        return ExitCode.CONFIG_ERROR

    planner = GenerationPlanner(config)
    plan = planner.plan(row_counts, seed=args.seed)

    generator = DataGenerator(plan)
    try:
        dfs = generator.generate()
    except ValueError as e:
        # The strategies refuse contradictory specs by raising - "5 unique
        # values from 2 allowed values", "a sequence needs a non-zero step" -
        # and this call was the one step of the three not wrapped, so a plain
        # config contradiction printed a traceback and the message the
        # strategy had carefully written was buried at the bottom of it.
        print(f"Error: {e}")
        return ExitCode.CONFIG_ERROR

    if not dfs:
        print(
            "Error: nothing was generated. Check that the config defines data "
            "sources and that --rows names them."
        )
        return ExitCode.CONFIG_ERROR

    if args.preview:
        for name, df in dfs.items():
            print(f"\n--- {name} ({df.height} rows) ---")
            print(df.head())
        return ExitCode.SUCCESS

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

    return ExitCode.SUCCESS


def _parse_row_counts(spec: str, known_datasets: set[str]) -> dict[str, int]:
    """Turn a --rows value into {dataset: count}.

    Accepts either a bare count applied to every dataset, or a comma-separated
    `dataset:count` list. Raises ValueError with a usable message rather than
    letting `int()` or tuple unpacking surface raw.
    """
    spec = spec.strip()
    if ":" not in spec:
        try:
            count = int(spec)
        except ValueError:
            raise ValueError(
                f"--rows must be a number or 'dataset:count' pairs, got {spec!r}"
            ) from None
        if count < 0:
            raise ValueError(f"--rows must not be negative, got {count}")
        return {name: count for name in known_datasets}

    counts: dict[str, int] = {}
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        name, sep, raw_count = part.partition(":")
        if not sep or not name.strip():
            raise ValueError(f"--rows entry {part!r} is not 'dataset:count'")
        name = name.strip()
        try:
            count = int(raw_count.strip())
        except ValueError:
            raise ValueError(
                f"--rows count for {name!r} must be a number, got {raw_count.strip()!r}"
            ) from None
        if count < 0:
            raise ValueError(f"--rows count for {name!r} must not be negative")
        if name not in known_datasets:
            known = ", ".join(sorted(known_datasets)) or "(none defined)"
            raise ValueError(
                f"--rows names unknown data source {name!r}. "
                f"The config defines: {known}"
            )
        counts[name] = count
    if not counts:
        raise ValueError(f"--rows produced no dataset counts from {spec!r}")
    return counts


def _write_df(df: pl.DataFrame, path: Path, fmt: str) -> None:
    if fmt == "csv":
        df.lazy().sink_csv(path)
    elif fmt == "parquet":
        df.lazy().sink_parquet(path)
    elif fmt == "json":
        df.write_json(path)
