# src/quivra/cli/formatting.py

from rich.console import Console
from rich.table import Table

from ..dry_run import ExecutionPlan


def print_execution_plan(plan: ExecutionPlan):
    """Prints the execution plan using Rich."""
    console = Console()
    console.print(
        f"\n[bold green]Execution Plan[/bold green] ({plan.metric_count} metrics to compute)"
    )

    if not plan.stages:
        console.print("  [yellow]No tasks to execute.[/yellow]")
        return

    # Simple output, can be expanded to use the full detailed output from original if needed
    # (Original `_print_execution_plan` was only 2 lines in the snippet I saw,
    # but likely had more or relying on plan object representation)

    # Let's create a table summary similar to what might be expected
    table = Table(show_header=True, header_style="bold magenta")
    table.add_column("Stage")
    table.add_column("Task")
    table.add_column("Metrics")

    for stage_idx, stage in enumerate(plan.stages):
        for task in stage.tasks:
            table.add_row(
                f"Stage {stage_idx + 1}", task.task_name, str(len(task.metrics))
            )

    console.print(table)
