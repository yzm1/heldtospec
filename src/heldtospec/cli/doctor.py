import argparse
import importlib.metadata
import os
import platform
import re
import sys
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from heldtospec.cli.errors import redact_for_display

from .. import __version__
from ..errors import _CREDENTIAL_KEYS, ConfigError, ExitCode
from .config_loader import load_configs_from_paths


def _core_dependencies() -> list[tuple[str, str]]:
    """Every package installing HeldToSpec itself pulls in.

    Read from the installed distribution's metadata for the same reason
    `_optional_dependencies` is: a hand-written list drifts. This one had,
    covering 6 of the 12 core requirements -- `packaging`, `questionary`,
    `requests`, `rstr`, `tabulate` and `tomli` were absent, so a broken
    `tabulate` produced a table of green ticks and no explanation.

    Requirements whose environment marker does not apply are skipped rather
    than reported missing: `tomli` is required only before 3.11, and calling it
    a problem on 3.13 would be a false alarm in the one command someone runs to
    rule out false alarms.
    """
    from importlib.metadata import PackageNotFoundError, metadata

    from packaging.requirements import InvalidRequirement, Requirement

    try:
        requires = metadata("heldtospec").get_all("Requires-Dist") or []
    except PackageNotFoundError:  # pragma: no cover - running from a checkout
        return []

    found: set[tuple[str, str]] = set()
    for entry in requires:
        if "extra ==" in entry:
            continue
        try:
            requirement = Requirement(entry)
        except InvalidRequirement:  # pragma: no cover - malformed metadata
            continue
        if requirement.marker is not None and not requirement.marker.evaluate():
            continue
        found.add((requirement.name, "Core"))
    return sorted(found)


def _optional_dependencies(
    exclude: frozenset[str] = frozenset(),
) -> list[tuple[str, str]]:
    """Every package an optional extra installs, labelled by that extra.

    Read from the installed distribution's own metadata, so it cannot drift
    from `pyproject.toml`. Aggregate extras -- `all`, `cloud` -- are skipped
    because they add nothing of their own, and `dev` and `docs` are for
    working on HeldToSpec rather than using it.

    Falling back to an empty list rather than raising: `doctor` exists to
    help someone whose install is already odd, and it should still print the
    core table if its own metadata lookup fails.
    """
    from importlib.metadata import PackageNotFoundError, metadata

    skip = {"all", "cloud", "dev", "docs"}
    try:
        requires = metadata("heldtospec").get_all("Requires-Dist") or []
    except PackageNotFoundError:  # pragma: no cover - running from a checkout
        return []

    found: dict[str, str] = {}
    for entry in requires:
        if "extra ==" not in entry:
            continue
        name = re.split(r"[\s<>=!\[;(]", entry.strip(), maxsplit=1)[0]
        # The marker looks like: extra == "s3"  (quoting varies by builder)
        extra = re.sub(r"""^[\s"']+|[\s"')]+$""", "", entry.split("extra ==")[1])
        if extra in skip or not name or name in exclude:
            continue
        # An extra that pulls a package another extra already named keeps the
        # first label; `fsspec` appears under s3, gcs and azure alike and is
        # already listed as Core.
        found.setdefault(name, extra)
    return sorted((name, label) for name, label in found.items())


def get_installed_version(package: str) -> str | None:
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return None


def _looks_like_a_secret(var_name: str) -> bool:
    """True when an environment variable's name suggests it holds a credential.

    Shares `errors._CREDENTIAL_KEYS` with the log redaction so the two cannot
    drift; `doctor` previously kept its own shorter list.
    """
    lowered = var_name.lower()
    return any(key in lowered for key in _CREDENTIAL_KEYS)


def check_dependencies(console: Console, quiet: bool = False) -> bool:
    """Render the dependency table. Returns True if a *core* package is
    missing, so the caller can exit non-zero."""
    table = Table(title="Dependencies", box=None)
    table.add_column("Package", style="cyan")
    # "Extra", not "Type": the value is now the name you type in
    # `pip install heldtospec[<extra>]`, which is the question someone
    # reading a "Not installed" row is about to ask. The old labels
    # were prose -- "Delta Lake" did not tell you it is `heldtospec[delta]`.
    table.add_column("Extra", style="magenta")
    table.add_column("Installed Version", style="green")
    table.add_column("Status", justify="center")

    core = _core_dependencies()

    # Derived from the extras rather than listed by hand. The hand-written
    # version covered 7 of the 13 optional extras: `stats`, `s3`, `gcs`,
    # `azure`, `observability` and `memory` were absent, so a user whose S3
    # source failed ran `doctor` and saw nothing about `s3fs`. A diagnostic
    # that reports on half of what can be missing sends people away confident
    # for the wrong reason.
    optional = _optional_dependencies(exclude=frozenset(name for name, _ in core))

    issues_found = False

    for pkg, pkg_type in core + optional:
        installed_ver = get_installed_version(pkg)

        if pkg_type == "Core":
            status = "✅" if installed_ver else "❌"
            if not installed_ver:
                issues_found = True
        else:
            status = "✅" if installed_ver else "⚪"

        display_ver = installed_ver if installed_ver else "Not installed"
        style = "dim" if not installed_ver else ""

        table.add_row(pkg, pkg_type, Text(display_ver, style=style), status)

    if not quiet or issues_found:
        console.print(table)
        console.print()

    # `issues_found` used to be computed and then dropped on the floor, so a
    # missing core dependency was displayed and then reported as success.
    return issues_found


def check_environment(console: Console, quiet: bool = False) -> None:
    heldtospec_vars = [k for k in os.environ if k.startswith("HELDTOSPEC_")]

    if not heldtospec_vars:
        if not quiet:
            console.print(
                Panel(
                    "No HELDTOSPEC_* environment variables found.", title="Environment"
                )
            )
            console.print()
        return

    table = Table(title="Environment Variables", box=None)
    table.add_column("Variable", style="cyan")
    table.add_column("Value", style="yellow")

    for var in sorted(heldtospec_vars):
        val = os.environ[var]
        # `doctor` output is what people paste into bug reports, so this has
        # to match the same vocabulary the log redaction uses. Its own list -
        # SECRET/KEY/PASSWORD/TOKEN - missed `pwd` and `auth`, so HELDTOSPEC_DB_PWD
        # and HELDTOSPEC_AUTH were printed in clear.
        if _looks_like_a_secret(var):
            val = "********"
        table.add_row(Text(var), Text(val))

    if not quiet:
        console.print(table)
        console.print()


def check_config(
    console: Console, config_path: str | None, quiet: bool = False
) -> bool:
    """Validate the config if one was given. Returns True if it is broken."""
    if not config_path:
        if not quiet:
            console.print(
                Panel(
                    "No configuration file provided to validate.",
                    title="Configuration",
                    border_style="dim",
                )
            )
        return False

    if not quiet:
        console.print(f"Validating configuration: [bold]{config_path}[/bold]")

    if not os.path.exists(config_path):
        console.print(f"[bold red]Error:[/bold red] File not found: {config_path}")
        return True

    try:
        # Loading checks schema and structure only. It reported
        # "Configuration is valid!" for a config naming a metric that does not
        # exist and for one using an unknown scope -- both rejected by
        # `--validate-config`, both failing at run time. The command someone
        # runs to diagnose their setup was the least thorough of the three, so
        # it now asks the same question through the same function.
        from ..metric_loader import discover_and_load_all_metrics
        from ..validator import collect_config_issues

        config = load_configs_from_paths([Path(config_path)])
        discover_and_load_all_metrics(current_config=config)
        issues = collect_config_issues(config)

        if issues:
            console.print("[bold red]❌ Configuration invalid:[/bold red]")
            for issue in issues:
                console.print(f"  [red]•[/red] {issue.message}")
                if issue.suggestion:
                    console.print(f"    [dim]{issue.suggestion}[/dim]")
            return True

        if not quiet:
            console.print("[bold green]✅ Configuration is valid![/bold green]")

            # Print summary
            # These read `config.datasets` and `config.checks`, neither of
            # which exists on RootConfig, so the summary never printed.
            console.print(f"  • Data sources: {len(config.data_sources)}")
            console.print(f"  • Analysis tasks: {len(config.analysis_tasks)}")
        return False

    except ConfigError as e:
        console.print(
            f"[bold red]❌ Configuration invalid:[/bold red] {redact_for_display(e)}"
        )
        return True
    except Exception as e:
        console.print(
            f"[bold red]❌ Unexpected error loading config:[/bold red] {redact_for_display(e)}"
        )
        return True


def run_doctor(config_path: str | None = None, quiet: bool = False) -> int:
    """Diagnose setup issues and environment configuration.

    Returns an exit code. `heldtospec doctor` used to exit 0 unconditionally -
    `run_doctor` returned None and `main.py` called `sys.exit(0)` - so it
    reported a missing core dependency or an invalid config and then told the
    caller everything was fine. A diagnostic command that cannot fail is no
    use in a setup script or CI.
    """
    console = Console()

    if not quiet:
        console.print(f"[bold]HeldToSpec Doctor[/bold] (v{__version__})")
        console.print(
            f"Python: {sys.version.split()[0]} ({platform.system()} {platform.machine()})"
        )
        console.print()

    deps_broken = check_dependencies(console, quiet=quiet)
    check_environment(console, quiet=quiet)
    config_broken = check_config(console, config_path, quiet=quiet)

    return ExitCode.CONFIG_ERROR if (deps_broken or config_broken) else ExitCode.SUCCESS


def register_doctor_commands(subparsers: argparse._SubParsersAction) -> None:
    """Register the doctor command."""
    parser = subparsers.add_parser(
        "doctor",
        help="Diagnose environment and configuration issues.",
        description="Report what HeldToSpec can see: interpreter, installed optional dependencies and their versions, HELDTOSPEC_* environment variables, and - with `-c` - whether a config loads and validates. Run this first when something behaves unexpectedly.",
    )
    parser.add_argument(
        "-c",
        "--config",
        # SUPPRESS, so that omitting it here leaves the root parser's `-c`
        # intact. argparse applies a subparser's defaults *after* the parent has
        # parsed, so a plain `default=None` overwrote the value the root `-c`
        # had already stored:
        #
        #   heldtospec -c config.yaml doctor  -> args.config = None   (ignored)
        #   heldtospec doctor -c config.yaml  -> args.config = "..."  (worked)
        #
        # The first form then reported "No configuration file provided to
        # validate" and exited 0, for a config it had been handed. `main.py`
        # already branches on both orderings - its comment reads "If from root
        # parser (-c ... doctor)" - so the intent was there and the value never
        # arrived.
        default=argparse.SUPPRESS,
        help="Path to configuration file to validate.",
    )
