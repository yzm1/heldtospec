import argparse
from pathlib import Path

import polars as pl
from rich.console import Console

from heldtospec.cli.diff_renderer import render_diff
from heldtospec.cli.errors import redact_for_display
from heldtospec.diff.models import DiffResult
from heldtospec.diff.schema import compare_schemas
from heldtospec.diff.stats import compare_stats
from heldtospec.errors import ExitCode


def register_diff_commands(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser(
        "diff",
        help="Compare two datasets",
        # "values that differ" promised a row-level comparison this does not
        # do. It is an aggregate diff, as DIFF.md says: reordering a column
        # leaves every statistic unchanged and is reported as no difference,
        # `--exit-code` included. Someone gating a deploy on that would ship
        # a dataset whose every value had moved.
        description=(
            "Compare two datasets by schema and aggregate statistics: columns\n"
            "gained, lost or retyped, row-count changes, and changed null\n"
            "counts, minima, maxima, means and standard deviations.\n"
            "\n"
            "This does not join rows by a key, so a change that leaves every\n"
            "statistic the same -- reordering a column, or swapping two\n"
            "values -- is reported as no difference. See docs/DIFF.md."
        ),
    )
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
    parser.add_argument(
        "--exit-code",
        action="store_true",
        help=(
            "Exit 1 when differences are found, like `git diff --exit-code`. "
            "Off by default so existing scripts keep their exit codes."
        ),
    )


def handle_diff_command(args: argparse.Namespace) -> int:
    console = Console()

    old_path = args.old
    new_path = args.new

    try:
        # Both sides go through the ingest registry, so `diff` reads exactly
        # what a validation run would - see `_load_dataset`, which replaced a
        # hand-maintained suffix list that mis-read .jsonl as CSV.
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

        # Opt-in, following `git diff --exit-code`: `heldtospec diff` reported 0
        # whether or not anything differed, so CI had nothing to gate on.
        # Making it unconditional would silently change the meaning of every
        # existing `heldtospec diff` in a pipeline, so it is a flag.
        if getattr(args, "exit_code", False) and _has_differences(result):
            return 1
        return 0

    except Exception as e:
        # Exit 2, not 1. With `--exit-code`, 1 means "the datasets differ" -
        # that is the whole point of the flag. Returning 1 for a failure too
        # made the two indistinguishable, so
        #
        #   heldtospec diff old.parquet new.parquet --exit-code || echo "changed"
        #
        # printed "changed" when the path was simply wrong. `git diff` keeps
        # them apart for the same reason, and heldtospec's own convention already
        # says 2 for a data-loading failure: all six loaders exit 2 for a
        # missing file (finding 464).
        console.print(f"[bold red]Error:[/bold red] {redact_for_display(e)}")
        return int(ExitCode.DATA_ERROR)


def _load_dataset(path_str: str) -> pl.DataFrame:
    """Read a dataset using the same machinery a real run would use.

    This dispatched on the suffix by hand - `.csv`, `.parquet`, `.json` - and
    fell back to "try parquet, then try CSV" for anything else. CSV does not
    fail on non-tabular input, so a `.jsonl` file, which heldtospec ingests fine,
    was read with its first JSON line as the *column name*::

        a.jsonl: really rows=2 cols=['id']
                 diff read  rows=1 cols=['{"id":1}']

    Both sides produced the same bogus column, so the report cheerfully said
    "No schema changes detected" over wrong row counts - worse than an error,
    because it looks like an answer. Delegating to the ingest registry removes
    the hand-maintained list entirely.
    """
    path = Path(path_str)
    if not path.is_file():
        raise ValueError(f"Not a file: {path}")

    from ..config import FileSource
    from ..ingest.registry import registry as source_registry

    source = FileSource(alias="_diff", path=str(path))
    plugin = source_registry.get_plugin(source)
    if plugin is None:
        raise ValueError(f"Unsupported file type for diff: '{path.name}'")
    return plugin.load(source).collect()


def _has_differences(result: DiffResult) -> bool:
    """True when the two datasets differ in schema, row count or statistics."""
    if result.schema_diff.has_changes:
        return True
    stats = result.stats_diff
    if stats is None:
        return False
    return bool(stats.row_count_diff or stats.column_diffs)
