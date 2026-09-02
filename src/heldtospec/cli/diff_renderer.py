# src/heldtospec/cli/diff_renderer.py
"""Rich console renderer for diff results.

This module provides Rich-based rendering for DiffResult data.
It is part of the CLI layer and should not be imported by library code.
"""

import json
from dataclasses import asdict

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from heldtospec.diff.models import DiffResult
from heldtospec.metric_result import json_safe


def render_diff(
    result: DiffResult,
    console: Console | None = None,
    output_format: str = "console",
) -> None:
    """Render a diff result to the console.

    Args:
        result: The DiffResult to render.
        console: Optional Rich Console instance. If None, a new one is created.
        output_format: Output format - "console" for rich formatting, "json" for JSON.
    """
    if console is None:
        console = Console()

    if output_format == "json":
        # A column holding `inf` (or a stat that comes out non-finite) made
        # json.dumps emit a bare `Infinity`/`NaN` token, which Python's own
        # loads accepts but which is invalid per RFC 8259 - jq, Go, JavaScript
        # and Postgres all reject it. Third instance of this defect in the
        # audit (see Findings 27 and 29), so it reuses the same helper.
        # allow_nan=False turns any future escape into a loud error rather
        # than silently invalid output.
        console.print(json.dumps(json_safe(asdict(result)), indent=2, allow_nan=False))
        return

    # Everything below that comes from the data - dataset names, column names,
    # dtype names, metric names - is wrapped in `Text`, which Rich renders
    # literally. Interpolating them into markup strings meant a column called
    # `[red]evil[/red]` was reported as `evil`, `[bogus tag]` was reported as
    # an empty cell, and `a[/b]c` killed the command outright:
    #
    #   MarkupError: closing tag '[/b]' at position 1 doesn't match any open tag
    #
    # Column names come out of the user's files, so brackets are ordinary.
    # Literal markup in *our* own labels ("[green]+ Added[/green]") is safe and
    # stays as it is.
    title = Text("Diff Report: ")
    title.append(result.dataset_name, style="bold")
    console.print(Panel(title, style="blue"))

    # Schema Diff
    schema = result.schema_diff
    if schema.has_changes:
        table = Table(
            title="Schema Changes", show_header=True, header_style="bold magenta"
        )
        table.add_column("Change Type", style="cyan")
        table.add_column("Column", style="white")
        table.add_column("Details", style="dim")

        for col in schema.added_columns:
            table.add_row("[green]+ Added[/green]", Text(col), "")

        for col in schema.removed_columns:
            table.add_row("[red]- Removed[/red]", Text(col), "")

        for change in schema.type_changes:
            table.add_row(
                "[yellow]~ Type Change[/yellow]",
                Text(change.column),
                Text(f"{change.old_type} -> {change.new_type}"),
            )

        console.print(table)
    else:
        console.print("[green]No schema changes detected.[/green]")

    # Stats Diff
    stats = result.stats_diff
    if stats:
        console.print(
            f"\n[bold]Row Count:[/bold] {stats.old_row_count} -> {stats.new_row_count} "
            f"({stats.row_count_diff:+d}, {stats.row_count_pct:+.2f}%)"
        )

        if stats.column_diffs:
            table = Table(title="Statistical Differences", show_header=True)
            table.add_column("Column")
            table.add_column("Metric")
            table.add_column("Old")
            table.add_column("New")
            table.add_column("Change")

            for col, diff in stats.column_diffs.items():
                for stat in diff.stats:
                    color = "red" if stat.pct_change < 0 else "green"
                    table.add_row(
                        Text(col),
                        Text(str(stat.metric)),
                        f"{stat.old_value:.4f}",
                        f"{stat.new_value:.4f}",
                        f"[{color}]{stat.pct_change:+.2f}%[/{color}]",
                    )
            console.print(table)
        else:
            console.print("[dim]No significant statistical differences found.[/dim]")
