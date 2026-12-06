from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING

import polars as pl
import yaml
from rich.console import Console

from heldtospec.cli.errors import redact_for_display
from heldtospec.contracts.generator import generate_contract
from heldtospec.errors import ExitCode
from heldtospec.infer import InferenceStrategy, SchemaInferer

if TYPE_CHECKING:
    from argparse import Namespace


def _load_dataframe(path: Path) -> pl.DataFrame:
    """Read a data file using the same machinery a real run would use.

    This used to dispatch on the suffix by hand - `.csv`, `.parquet`, `.json`,
    and everything else falling through to `pl.read_parquet`. A `.jsonl` file,
    which heldtospec ingests perfectly well, therefore died with::

        Error loading data: parquet: File out of specification: The file must
        end with PAR1

    The formats heldtospec supports are decided by the ingest plugin and loader
    registries, both extensible at runtime, so a second list here could only
    drift. Same fix as `builder/utils/inspection.py`.
    """
    from heldtospec.config import FileSource
    from heldtospec.ingest.registry import registry as source_registry

    source = FileSource(alias="_contract_init", path=str(path))
    plugin = source_registry.get_plugin(source)
    if plugin is None:
        raise ValueError(f"Unsupported file type for contract init: '{path.name}'")
    return plugin.load(source).collect()


def handle_contract_init(args: Namespace) -> int:
    """Generate a contract from a data file. Returns an exit code.

    It used to return None and call `sys.exit(1)` from inside on a load
    failure, while `main.py` ignored the result and called `sys.exit(0)`
    unconditionally - so a write failure surfaced as a bare traceback rather
    than a reported error.
    """
    console = Console()
    path = Path(args.path)

    try:
        df = _load_dataframe(path)
    except Exception as e:
        console.print(
            f"[bold red]Error loading data:[/bold red] {redact_for_display(e)}"
        )
        return ExitCode.DATA_ERROR

    with console.status("[bold green]Inferring contract..."):
        # Contracts imply strictness, so infer strictly.
        inferer = SchemaInferer(strategy=InferenceStrategy.STRICT)
        schema = inferer.infer(df)

        contract = generate_contract(schema, name=args.name, strictness="moderate")
        out_data = {"contract": contract.model_dump(by_alias=True, exclude_none=True)}
        yaml_str = yaml.dump(out_data, sort_keys=False)

    if args.output:
        try:
            Path(args.output).write_text(yaml_str, encoding="utf-8")
        except OSError as e:
            console.print(
                f"[bold red]Could not write contract:[/bold red] {redact_for_display(e)}"
            )
            return ExitCode.UNEXPECTED_ERROR
        console.print(f"[green]Contract written to {args.output}[/green]")
    else:
        sys.stdout.write(yaml_str)

    return ExitCode.SUCCESS
