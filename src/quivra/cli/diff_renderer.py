# src/quivra/cli/diff_renderer.py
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

from quivra.diff.models import DiffResult


def render_diff(
    result: DiffResult, console: Console = None, output_format: str = "console"
):
    """Render a diff result to the console.

    Args:
        result: The DiffResult to render.
        console: Optional Rich Console instance. If None, a new one is created.
        output_format: Output format - "console" for rich formatting, "json" for JSON.
    """
    if console is None:
        console = Console()

    if output_format == "json":
        console.print(json.dumps(asdict(result), indent=2))
        return

    console.print(
        Panel(f"Diff Report: [bold]{result.dataset_name}[/bold]", style="blue")
    )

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
            table.add_row("[green]+ Added[/green]", col, "")

        for col in schema.removed_columns:
            table.add_row("[red]- Removed[/red]", col, "")

        for change in schema.type_changes:
            table.add_row(
                "[yellow]~ Type Change[/yellow]",
                change.column,
                f"{change.old_type} -> {change.new_type}",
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
                        col,
                        stat.metric,
                        f"{stat.old_value:.4f}",
                        f"{stat.new_value:.4f}",
                        f"[{color}]{stat.pct_change:+.2f}%[/{color}]",
                    )
            console.print(table)
        else:
            console.print("[dim]No significant statistical differences found.[/dim]")
