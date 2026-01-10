import argparse
import sys
from pathlib import Path

import polars as pl
import yaml
from rich.console import Console

from quivra.contracts.generator import generate_contract
from quivra.infer import InferenceStrategy, SchemaInferer


def register_contract_init_command(subparsers):
    # Depending on how subcommands are structured in main.py, we might attach to `contract` parser or create new
    # The main.py uses register_contract_commands which likely adds `contract` subcommand.
    pass


def register_contract_commands_extension(parser):
    # This should be called by the main contract registry
    sub = parser.add_subparsers(dest="contract_command", help="Contract commands")

    # Init
    init_parser = sub.add_parser("init", help="Initialize a contract from data")
    init_parser.add_argument("path", help="Path to data file")
    init_parser.add_argument("--name", help="Contract name", default="dataset")
    init_parser.add_argument("--output", "-o", help="Output file")

    # Lint/Verify should be here too if they are subcommands of `contract`
    # ...


def handle_contract_init(args):
    console = Console()
    path = Path(args.path)

    # Load data (reuse inference loading logic or simplify)
    try:
        if str(path).endswith(".csv"):
            df = pl.read_csv(path)
        elif str(path).endswith(".parquet"):
            df = pl.read_parquet(path)
        elif str(path).endswith(".json"):
            df = pl.read_json(path)
        else:
            df = pl.read_parquet(path)  # default
    except Exception as e:
        console.print(f"[bold red]Error loading data:[/bold red] {e}")
        sys.exit(1)

    with console.status("[bold green]Inferring contract..."):
        # Infer Schema first
        inferer = SchemaInferer(
            strategy=InferenceStrategy.STRICT
        )  # Contracts imply strictness usually
        schema = inferer.infer(df)

        # Generate Contract
        contract = generate_contract(schema, name=args.name, strictness="moderate")

        # Dump to YAML
        # Pydantic dump
        data = contract.model_dump(by_alias=True, exclude_none=True)
        # Wrap in contract: {}
        out_data = {"contract": data}

        yaml_str = yaml.dump(out_data, sort_keys=False)

    if args.output:
        Path(args.output).write_text(yaml_str)
        console.print(f"[green]Contract written to {args.output}[/green]")
    else:
        print(yaml_str)
