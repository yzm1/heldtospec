import json
from pathlib import Path
from typing import Any

import polars as pl
from rich.console import Console
from rich.table import Table

from .base import OutputTarget
from .registry import register_output

console = Console()


@register_output("json")
class JsonOutput(OutputTarget):
    def write(self, result: Any, config: dict[str, Any]) -> None:
        # result is ValidationResult from quivra.api
        df = result.results
        output_path = config.get("path")

        # Convert to row-oriented JSON
        json_data = df.to_dicts()

        json_str = json.dumps(json_data, indent=2, default=str)

        if output_path:
            p = Path(output_path)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json_str)
            console.print(f"[green]✓ Results written to {output_path}[/green]")
        else:
            print(json_str)


@register_output("csv")
class CsvOutput(OutputTarget):
    def write(self, result: Any, config: dict[str, Any]) -> None:
        df = result.results
        output_path = config.get("path")

        if output_path:
            p = Path(output_path)
            p.parent.mkdir(parents=True, exist_ok=True)
            df.write_csv(p)
            console.print(f"[green]✓ Results written to {output_path}[/green]")
        else:
            print(df.write_csv())


@register_output("parquet")
class ParquetOutput(OutputTarget):
    def write(self, result: Any, config: dict[str, Any]) -> None:
        df = result.results
        output_path = config.get("path")

        if not output_path:
            raise ValueError("Parquet output requires 'path' in config")

        p = Path(output_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        df.write_parquet(p)
        console.print(f"[green]✓ Results written to {output_path}[/green]")


@register_output("stdout")
class StdoutOutput(OutputTarget):
    def write(self, result: Any, config: dict[str, Any]) -> None:
        df = result.results

        # Sort columns to put task_name, metric, column, value, passed first
        desired_order = ["task_name", "metric", "column", "value", "passed"]
        cols = df.columns
        new_order = []
        for c in desired_order:
            if c in cols:
                new_order.append(c)
        for c in cols:
            if c not in new_order:
                new_order.append(c)

        df = df.select(new_order)

        if df.is_empty():
            console.print("No results.")
            return

        # Use rich table
        table = Table(title="Validation Results")

        # Add columns with styling for passed column
        passed_col_idx = None
        for idx, col in enumerate(df.columns):
            if col == "passed":
                passed_col_idx = idx
                table.add_column(col, justify="center")
            else:
                table.add_column(col)

        # Add rows with colorized pass/fail
        # Limit rows if too many?
        max_rows = config.get("max_rows", 100)

        for i, row in enumerate(df.iter_rows()):
            if i >= max_rows:
                table.add_row(*["..."] * len(df.columns))
                break

            # Colorize the row based on passed status
            row_values = []
            for idx, val in enumerate(row):
                if idx == passed_col_idx and val is not None:
                    # Colorize pass/fail
                    if val is True or str(val).lower() == "true":
                        row_values.append("[green]✓ PASS[/green]")
                    elif val is False or str(val).lower() == "false":
                        row_values.append("[red]✗ FAIL[/red]")
                    else:
                        row_values.append(str(val))
                else:
                    row_values.append(str(val) if val is not None else "")

            table.add_row(*row_values)

        console.print(table)
