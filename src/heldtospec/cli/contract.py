import logging
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.panel import Panel

from heldtospec.api import ValidationResult
from heldtospec.cli.contract_init import handle_contract_init
from heldtospec.contracts.docs_generator import generate_markdown
from heldtospec.contracts.mapper import checks_to_v1_config, contract_to_checks
from heldtospec.contracts.models import unresolvable_column_types
from heldtospec.contracts.parser import load_contract
from heldtospec.errors import ConfigError, ExitCode

logger = logging.getLogger(__name__)
console = Console()


def lint_contract(contract_path: Path) -> int:
    """
    Validate a contract file syntax and structure.
    """
    logger.info(f"Linting contract file: {contract_path}")

    try:
        contract_file = load_contract(contract_path)

        # A type that resolves to neither an alias nor a Polars dtype cannot
        # match any column. Left to `verify`, it surfaces as "Data failed
        # contract verification" -- blaming the data for a defect in the
        # contract, and sending the wrong person to investigate. Catching it
        # here is what lint is for.
        unresolvable = unresolvable_column_types(contract_file.contract)
        if unresolvable:
            console.print(
                Panel(
                    "[red]✗ Contract declares column types that cannot match "
                    "any data:[/red]\n"
                    + "\n".join(
                        f"  • {name}: {declared!r}" for name, declared in unresolvable
                    )
                    + "\n\nUse a Polars dtype name or one of its aliases "
                    "(string, int64, float64, boolean, date, ...).",
                    title="Contract Lint Error",
                    border_style="red",
                )
            )
            return ExitCode.CONFIG_ERROR

        # If we get here, basic validation passed
        console.print(
            Panel(
                f"[green]✓ Contract '{contract_file.contract.name}' (v{contract_file.contract.version}) is valid.[/green]\n"
                f"Owner: {contract_file.contract.owner.team if contract_file.contract.owner else 'not specified'}\n"
                f"Columns: {len(contract_file.contract.data_schema.columns)}",
                title="Contract Lint Success",
                border_style="green",
            )
        )
        return ExitCode.SUCCESS

    except ConfigError as e:
        console.print(
            Panel(
                f"[red]✗ Contract validation failed:[/red]\n{e}",
                title="Contract Lint Error",
                border_style="red",
            )
        )
        return ExitCode.CONFIG_ERROR
    except FileNotFoundError as e:
        # A missing contract file is not an internal error. The message already
        # said "Contract file not found: missing.yaml" while the panel called it
        # "Unexpected error" and the command exited 5 - the code docs/CLI.md
        # documents as "Unexpected internal error", inviting a bug report. Every
        # other path in heldtospec treats an absent file as the user's problem: the
        # main run exits 1 for a missing config, and all six data loaders exit 2
        # for a missing data file (finding 464).
        console.print(
            Panel(
                f"[red]✗ {e}[/red]",
                title="Contract Lint Error",
                border_style="red",
            )
        )
        return ExitCode.CONFIG_ERROR
    except Exception as e:
        console.print(
            Panel(
                f"[red]✗ Unexpected error:[/red]\n{e}",
                title="Contract Lint Error",
                border_style="red",
            )
        )
        return ExitCode.UNEXPECTED_ERROR


#: How many breaches to name before summarising the rest. A contract over a
#: wide table can fail on dozens of columns at once, and a panel that scrolls
#: is no more useful than one that says nothing.
_MAX_LISTED_BREACHES = 10


def _why_it_failed(pipeline_result: object) -> str:
    """Name the columns that broke the contract, and how.

    The panel said only "Data failed contract verification". A contract exists
    to say *what changed*, and being told that something did, without which
    column or which rule, is close to useless on a wide table -- the user's
    next step was to re-run at a lower log level and read Polars expression
    errors.

    The information was there the whole time: `run_pipeline` returns a
    `ValidationResult` carrying the violations, and this branch discarded it.

    A removed column already produced a good message, because that failure is
    raised as a config error before the pipeline starts. The two most common
    drifts -- a constraint breached, and a column whose type changed -- both
    reached this panel and said nothing.
    """
    violations = list(getattr(pipeline_result, "violations", None) or [])
    lines: list[str] = []
    for breach in violations[:_MAX_LISTED_BREACHES]:
        column = breach.get("column")
        where = f"{column}: " if column else ""
        lines.append(
            f"  • {where}{breach.get('metric')} was {breach.get('value')}, "
            f"expected {breach.get('threshold_type')} {breach.get('threshold')}"
        )
    if len(violations) > _MAX_LISTED_BREACHES:
        lines.append(f"  ... and {len(violations) - _MAX_LISTED_BREACHES} more")

    # A column whose type changed does not breach a threshold: the constraint
    # built for its old type cannot be evaluated at all, so it arrives here as
    # an error record rather than a violation.
    for failure in _error_records(pipeline_result)[:_MAX_LISTED_BREACHES]:
        lines.append(f"  • {failure}")

    if not lines:
        return "The run reported no violations; re-run with -v for detail."
    return "\n".join(lines)


def _error_records(pipeline_result: object) -> list[str]:
    """Checks that could not be evaluated, described one per line."""
    frame = getattr(pipeline_result, "results", None)
    if frame is None or not hasattr(frame, "columns") or "error" not in frame.columns:
        return []
    described: list[str] = []
    for row in frame.to_dicts():
        if not row.get("error"):
            continue
        # `TASK_EXECUTION_ERROR` is a synthetic row the executor adds to carry
        # a task-level message; here it only restates "N metric errors" beside
        # the individual errors it is counting. `DATASOURCE_ERROR` is kept: a
        # source that could not be read is the whole reason a check is absent.
        if row.get("metric") == "TASK_EXECUTION_ERROR":
            continue
        column = row.get("column")
        where = f"{column}: " if column else ""
        # First line only. Polars appends the failing expression and the one
        # it was nested in, which is four lines of internals in a panel that
        # exists to say which column drifted.
        reason = str(row["error"]).strip().splitlines()[0]
        described.append(f"{where}{row.get('metric')} could not run: {reason}")
    return described


def verify_contract(contract_path: Path, data_path: Path) -> int:
    """
    Verify a dataset against a contract.
    """
    logger.info(f"Verifying contract {contract_path} against data {data_path}")

    try:
        contract_file = load_contract(contract_path)
    except ConfigError as e:
        console.print(Panel(f"[red]Contract load failed:[/red] {e}", style="red"))
        return ExitCode.CONFIG_ERROR
    except FileNotFoundError as e:
        # `lint` and `docs` gained this handler when a missing contract was
        # found to exit 5; `verify` did not, because the parser raises the
        # builtin FileNotFoundError and only ConfigError was caught here. It
        # escaped to main(), which had no handler, so Python printed a
        # traceback and exited 1 -- close enough to the other two that the
        # test asserting all three agree passed for the wrong reason. Adding a
        # top-level handler to main() turned that 1 into a 5 and exposed it.
        console.print(
            Panel(
                f"[red]✗ {e}[/red]",
                title="Contract Verification Error",
                border_style="red",
            )
        )
        return ExitCode.CONFIG_ERROR

    # Generate checks
    # Use a generic dataset name since we are verifying a single file
    dataset_name = "verified_dataset"
    checks = contract_to_checks(contract_file.contract, dataset_name=dataset_name)

    if not checks:
        # Not success. "Verified" has to mean something was verified, and a
        # contract that produces no checks verifies nothing - either it is
        # empty or the mapper could not turn any of it into a check. Reporting
        # SUCCESS here told the user their data matched a contract that had
        # not been applied to it.
        console.print(
            Panel(
                f"[red]✗ Contract '{contract_file.contract.name}' produced no "
                f"checks, so nothing was verified.[/red]\n"
                f"Add column constraints or an SLA to the contract, or check "
                f"that its schema section is populated.",
                title="Contract Verification Error",
                border_style="red",
            )
        )
        return ExitCode.CONFIG_ERROR

    # Convert to v1 config
    config = checks_to_v1_config(checks, data_path)

    # Run pipeline
    try:
        # Import here to avoid circular import - main.py imports contract.py
        from heldtospec.cli.main import run_pipeline

        pipeline_result = run_pipeline(config)
        if isinstance(pipeline_result, ValidationResult):
            exit_code = ExitCode(pipeline_result.exit_code)
        else:
            # Compatibility for embedded runners and test doubles that still
            # expose the historical tuple contract.
            _, legacy_exit_code, _ = pipeline_result
            exit_code = ExitCode(legacy_exit_code)

        if exit_code == ExitCode.SUCCESS:
            console.print(
                Panel(
                    f"[green]✓ Data matches contract '{contract_file.contract.name}'[/green]",
                    title="Contract Verification Success",
                    border_style="green",
                )
            )
        else:
            console.print(
                Panel(
                    "[red]✗ Data failed contract verification[/red]\n\n"
                    + _why_it_failed(pipeline_result),
                    title="Contract Verification Failed",
                    border_style="red",
                )
            )

        return exit_code

    except ConfigError as e:
        # Data that does not match the contract is the situation this command
        # exists to detect, not a bug in heldtospec. A contract naming a column the
        # data no longer has raises ConfigError out of planning:
        #
        #   Task 'contract_check_3' column pattern 'amount' matches no resolved
        #   column. Available: ['id', 'total']
        #
        # which the blanket handler below reported as exit 5, UNEXPECTED_ERROR -
        # "This may be a bug. Please report it." A renamed or dropped column is
        # the most ordinary contract breach there is, and it is a violation:
        # exit 3, the same code the out-of-range case already returns.
        console.print(
            Panel(
                f"[red]✗ Data does not match contract "
                f"'{contract_file.contract.name}'[/red]\n\n{e}",
                title="Contract Verification Failed",
                border_style="red",
            )
        )
        return ExitCode.THRESHOLD_VIOLATION

    except Exception as e:
        console.print(
            Panel(f"[red]Verification execution failed:[/red] {e}", style="red")
        )
        return ExitCode.UNEXPECTED_ERROR


def generate_contract_docs(contract_path: Path, output_path: Path | None = None) -> int:
    """
    Generate markdown documentation from a contract file.

    Args:
        contract_path: Path to the contract YAML file
        output_path: Optional output path for the markdown file (defaults to stdout)

    Returns:
        Exit code (0 for success, non-zero for error)
    """
    logger.info(f"Generating documentation for contract: {contract_path}")

    try:
        contract_file = load_contract(contract_path)

        if output_path:
            with open(output_path, "w", encoding="utf-8") as f:
                generate_markdown(contract_file.contract, f)

            console.print(
                Panel(
                    f"[green]✓ Documentation generated:[/green]\n{output_path}",
                    title="Contract Documentation",
                    border_style="green",
                )
            )
        else:
            # Write to stdout
            import sys

            generate_markdown(contract_file.contract, sys.stdout)

        return ExitCode.SUCCESS

    except FileNotFoundError as e:
        # See the lint handler above: a missing file is the user's problem, not
        # an internal error.
        console.print(
            Panel(
                f"[red]✗ {e}[/red]",
                title="Documentation Error",
                border_style="red",
            )
        )
        return ExitCode.CONFIG_ERROR
    except ConfigError as e:
        console.print(
            Panel(
                f"[red]✗ Contract load failed:[/red]\n{e}",
                title="Documentation Error",
                border_style="red",
            )
        )
        return ExitCode.CONFIG_ERROR
    except Exception as e:
        console.print(
            Panel(
                f"[red]✗ Unexpected error:[/red]\n{e}",
                title="Documentation Error",
                border_style="red",
            )
        )
        return ExitCode.UNEXPECTED_ERROR


def register_contract_commands(subparsers: Any) -> None:
    """
    Register contract-related subcommands.
    """
    contract_parser = subparsers.add_parser(
        "contract",
        help="Manage data contracts",
        description="Manage data contracts: lint one for correctness, scaffold a new one, verify a dataset against it, or render it as documentation. A contract states declaratively what a dataset must look like, which HeldToSpec compiles into validation checks.",
    )
    contract_subparsers = contract_parser.add_subparsers(
        dest="contract_command", required=True
    )

    # lint command
    lint_parser = contract_subparsers.add_parser(
        "lint", help="Validate contract syntax"
    )
    lint_parser.add_argument("path", type=Path, help="Path to the contract YAML file")

    # init command
    init_parser = contract_subparsers.add_parser(
        "init", help="Initialize a contract from data"
    )
    init_parser.add_argument("path", help="Path to data file")
    init_parser.add_argument("--name", help="Contract name", default="dataset")
    init_parser.add_argument("--output", "-o", help="Output file")

    # verify command
    verify_parser = contract_subparsers.add_parser(
        "verify", help="Verify data against a contract"
    )
    verify_parser.add_argument(
        "contract_path", type=Path, help="Path to the contract YAML file"
    )
    verify_parser.add_argument(
        "data_path", type=Path, help="Path to the data file (CSV, Parquet, JSON)"
    )

    # docs command
    docs_parser = contract_subparsers.add_parser(
        "docs", help="Generate markdown documentation from contract"
    )
    docs_parser.add_argument(
        "contract_path", type=Path, help="Path to the contract YAML file"
    )
    docs_parser.add_argument(
        "--output", "-o", type=Path, help="Output markdown file (defaults to stdout)"
    )


def handle_contract_command(args: Any) -> int:
    """Dispatch a `heldtospec contract ...` subcommand and return its exit code.

    Every branch used to end `return ExitCode.SUCCESS if result == 0 else
    ExitCode.CONFIG_ERROR`, which threw away the code the callee had just
    worked out. `verify_contract` returns the pipeline's own exit code -
    THRESHOLD_VIOLATION when the data breached a threshold, DATA_ERROR when it
    could not be read, METRIC_ERROR when a metric blew up - and all of them
    were reported as CONFIG_ERROR. A CI job could not tell "your contract file
    is broken" from "your data failed its quality checks".
    """
    if args.contract_command == "lint":
        return lint_contract(args.path)
    elif args.contract_command == "verify":
        return verify_contract(args.contract_path, args.data_path)
    elif args.contract_command == "init":
        return handle_contract_init(args)
    elif args.contract_command == "docs":
        return generate_contract_docs(args.contract_path, args.output)
    return ExitCode.CONFIG_ERROR
