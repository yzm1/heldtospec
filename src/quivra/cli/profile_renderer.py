# src/quivra/cli/profile_renderer.py
"""Rich console renderer for table profiles.

This module provides Rich-based rendering for TableProfile data.
It is part of the CLI layer and should not be imported by library code.
"""

import json
from dataclasses import asdict

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.tree import Tree

from quivra.metric_result import json_safe
from quivra.profile.models import ColumnProfile, TableProfile


def render_profile(
    profile: TableProfile,
    console: Console | None = None,
    output_format: str = "console",
) -> None:
    """Render a table profile to the console.

    Args:
        profile: The TableProfile to render.
        console: Optional Rich Console instance. If None, a new one is created.
        output_format: Output format - "console" for rich formatting, "json" for JSON.
    """
    if console is None:
        console = Console()

    if output_format == "json":
        # A column holding `inf` makes the computed stats non-finite, and
        # json.dumps then emits a bare `Infinity` token - accepted by Python's
        # own loads but invalid per RFC 8259, so jq, Go and JavaScript reject
        # it. Fourth instance in this audit (Findings 27, 29, 79), reusing the
        # shared helper; allow_nan=False makes any future escape loud.
        console.print(
            json.dumps(
                json_safe(asdict(profile)), indent=2, default=str, allow_nan=False
            )
        )
        return

    # Console Rendering
    # Text, not markup: the dataset name is a filename and column names come
    # from the data, so brackets are ordinary. Interpolated as markup they
    # killed `quivra profile` outright:
    #   MarkupError: closing tag '[/bold]' at position 30 ...
    title = Text("Table Profile: ")
    title.append(str(profile.name), style="bold")
    console.print(Panel(title, style="blue"))

    grid = Table.grid(expand=True)
    grid.add_column()
    grid.add_column(justify="right")
    grid.add_row("Rows:", f"{profile.row_count:,}")
    grid.add_row("Columns:", str(profile.column_count))
    grid.add_row("Size:", f"{profile.size_bytes / 1024 / 1024:.2f} MB")
    console.print(grid)
    console.print()

    if profile.warnings:
        warning_text = Text()
        for index, warning in enumerate(profile.warnings):
            if index:
                warning_text.append("\n")
            warning_text.append(f"⚠️  {warning}")
        console.print(
            Panel(
                warning_text,
                title="[bold yellow]Table Warnings[/bold yellow]",
                style="yellow",
            )
        )
        console.print()

    for _col_name, col_prof in profile.columns.items():
        _render_column(col_prof, console)
        console.print()


def _render_column(col: ColumnProfile, console: Console) -> None:
    """Render a single column profile to the console."""
    heading = Text("──────── Column: ")
    heading.append(str(col.name), style="bold")
    heading.append(f" ({col.dtype}) ────────")
    console.print(heading)

    # Basic stats
    grid = Table.grid(expand=True)
    grid.add_column()
    grid.add_column(justify="right")

    non_null = col.total_count - col.null_count
    grid.add_row("Non-null:", f"{non_null:,} ({100 - col.null_pct:.2f}%)")
    grid.add_row("Null:", f"{col.null_count:,} ({col.null_pct:.2f}%)")

    console.print(grid)

    # Specific stats
    if col.numeric_stats:
        numeric_stats = col.numeric_stats
        t = Table(show_header=False, box=None)
        t.add_column()
        t.add_column(justify="right")
        t.add_row("Mean", f"{numeric_stats.mean:.2f}")
        t.add_row("Std", f"{numeric_stats.std:.2f}")
        t.add_row("Min", f"{numeric_stats.min:.2f}")
        t.add_row("Max", f"{numeric_stats.max:.2f}")
        t.add_row("Zeros", f"{numeric_stats.zeros}")
        console.print(t)

    if col.string_stats:
        string_stats = col.string_stats
        t = Table(show_header=False, box=None)
        t.add_column()
        t.add_column(justify="right")
        t.add_row("Distinct", f"{string_stats.distinct_count}")
        t.add_row("Avg Len", f"{string_stats.avg_length:.2f}")
        console.print(t)

        if string_stats.top_values:
            console.print("[dim]Top Values:[/dim]")
            for val, count in string_stats.top_values.items():
                console.print(f"  {val}: {count}")

    if col.temporal_stats:
        temporal_stats = col.temporal_stats
        console.print(f"Range: {temporal_stats.min} to {temporal_stats.max}")

    if col.boolean_stats:
        boolean_stats = col.boolean_stats
        console.print(
            f"True: {boolean_stats.true_count}, False: {boolean_stats.false_count}"
        )

    if col.warnings:
        console.print("[bold yellow]Warnings:[/bold yellow]")
        for w in col.warnings:
            console.print(f"  ⚠️  {w}")
