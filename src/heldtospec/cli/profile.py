import argparse
from pathlib import Path

import polars as pl
from rich.console import Console

from heldtospec.cli.errors import redact_for_display
from heldtospec.cli.profile_renderer import render_profile
from heldtospec.errors import ExitCode
from heldtospec.profile.core import profile_table


def register_profile_commands(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser(
        "profile",
        help="Profile a dataset",
        description="Summarise a dataset - types, null rates, cardinality and distributions - to understand data you have not validated yet. Read-only; it writes no config.",
    )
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


def _load_dataframe(path: Path) -> pl.DataFrame:
    """Read a dataset through the ingest layer, as a real run would.

    The old chain handled csv/parquet/json and fell back to "try parquet,
    then try CSV". CSV does not fail on non-tabular input, so the fallback
    laundered anything into a plausible-looking frame:

        d.jsonl (4 rows)  -> profile reported Rows: 3   (line 1 eaten as header)
        notes.txt (prose) -> profile reported Rows: 0, Columns: 1, exit 0

    A profile of a file heldtospec cannot read is worse than an error, because it
    looks like an answer. Same fix as diff, infer and contract init.
    """
    from heldtospec.config import FileSource
    from heldtospec.ingest.registry import registry as source_registry

    if not path.is_file():
        raise ValueError(f"Not a file: {path}")
    source = FileSource(alias="_profile", path=str(path))
    plugin = source_registry.get_plugin(source)
    if plugin is None:
        raise ValueError(f"Unsupported file type for profile: '{path.name}'")
    return plugin.load(source).collect()


def handle_profile_command(args: argparse.Namespace) -> int:
    """Profile a dataset. Returns an exit code.

    Returned None before, while `main.py` called `sys.exit(0)`.
    """
    console = Console()
    path = Path(args.path)

    try:
        df = _load_dataframe(path)

        with console.status("[bold green]Profiling data..."):
            profile = profile_table(df, name=path.name, minimal=args.minimal)

        render_profile(profile, console, output_format=args.format)
        return ExitCode.SUCCESS

    except Exception as e:
        console.print(f"[bold red]Error:[/bold red] {redact_for_display(e)}")
        return ExitCode.DATA_ERROR
