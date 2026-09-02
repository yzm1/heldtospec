import argparse
from pathlib import Path

from heldtospec.config.loader import ConfigLoader
from heldtospec.errors import ConfigError, ExitCode
from heldtospec.lineage.analyzer import ImpactAnalyzer
from heldtospec.lineage.builder import LineageBuilder
from heldtospec.lineage.models import Node, NodeType
from heldtospec.lineage.renderers.dot import DotRenderer
from heldtospec.lineage.renderers.mermaid import MermaidRenderer
from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.registry import get_all_metrics


def register_lineage_commands(subparsers: argparse._SubParsersAction) -> None:
    lineage_parser = subparsers.add_parser(
        "lineage",
        help="Lineage and impact analysis",
        description="Trace how datasets, columns and checks depend on one another: what a config touches, what a change would affect, and whether the declared relationships hold.",
    )
    lineage_subparsers = lineage_parser.add_subparsers(
        dest="lineage_command", required=True
    )

    # Show command
    show_parser = lineage_subparsers.add_parser("show", help="Show lineage graph")
    show_parser.add_argument(
        "-c", "--config", required=True, help="Path to config file(s)", nargs="+"
    )
    show_parser.add_argument(
        "--format", choices=["mermaid", "dot"], default="mermaid", help="Output format"
    )
    show_parser.add_argument(
        "--orientation", default="LR", help="Graph orientation (LR, TD, etc.)"
    )

    # Impact command
    impact_parser = lineage_subparsers.add_parser(
        "impact", help="Analyze impact of changes"
    )
    impact_parser.add_argument(
        "-c", "--config", required=True, help="Path to config file(s)", nargs="+"
    )
    group = impact_parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--column", help="Column name (dataset.column)")
    group.add_argument("--dataset", help="Dataset name")
    group.add_argument("--file", help="File path")

    # Deps command
    deps_parser = lineage_subparsers.add_parser(
        "deps", help="Show dependencies of a node"
    )
    deps_parser.add_argument(
        "-c", "--config", required=True, help="Path to config file(s)", nargs="+"
    )
    deps_parser.add_argument("--check", required=True, help="Check name")

    # Validate command
    validate_parser = lineage_subparsers.add_parser(
        "validate", help="Validate lineage graph"
    )
    validate_parser.add_argument(
        "-c", "--config", required=True, help="Path to config file(s)", nargs="+"
    )


def handle_lineage_command(args: argparse.Namespace) -> int:
    """Dispatch a `heldtospec lineage ...` subcommand and return its exit code.

    Every handler returned None while `main.py` called `sys.exit(0)`, so all
    four reported success no matter what: a config that failed to load, a
    malformed `--column`, and - most pointedly - `lineage validate` printing a
    list of problems. A validate subcommand that cannot fail is no use in the
    CI gate that is its reason to exist.
    """
    if args.lineage_command == "show":
        return _handle_show(args)
    elif args.lineage_command == "impact":
        return _handle_impact(args)
    elif args.lineage_command == "deps":
        return _handle_deps(args)
    elif args.lineage_command == "validate":
        return _handle_validate(args)
    return ExitCode.CONFIG_ERROR


def _handle_show(args: argparse.Namespace) -> int:
    config_paths = [Path(p) for p in args.config]
    loader = ConfigLoader()
    try:
        config = loader.load_configs(config_paths)
    except ConfigError as e:
        print(f"Error loading config: {e}")
        return ExitCode.CONFIG_ERROR

    builder = LineageBuilder(config)
    graph = builder.build()

    if args.format == "mermaid":
        print(MermaidRenderer(graph).render(orientation=args.orientation))
    elif args.format == "dot":
        print(DotRenderer(graph).render(rankdir=args.orientation))

    return ExitCode.SUCCESS


def _handle_impact(args: argparse.Namespace) -> int:
    config_paths = [Path(p) for p in args.config]
    loader = ConfigLoader()
    try:
        config = loader.load_configs(config_paths)
    except ConfigError as e:
        print(f"Error loading config: {e}")
        return ExitCode.CONFIG_ERROR

    builder = LineageBuilder(config)
    graph = builder.build()
    analyzer = ImpactAnalyzer(graph)

    affected_nodes: list[Node] = []
    target = ""

    # "No impact found" is a legitimate answer for a node that exists and
    # nothing depends on. It was also the answer for a node that is not in the
    # graph at all - a typo in --dataset read as "nothing depends on this",
    # with exit 0. The two are now distinguished.
    node_id = ""
    if args.column:
        if "." not in args.column:
            print("Error: Column must be specified as 'dataset.column'")
            return ExitCode.CONFIG_ERROR
        dataset, column = args.column.split(".", 1)
        target = f"Column '{args.column}'"
        node_id = f"column:{dataset}.{column}"
        affected_nodes = analyzer.get_impact_column(dataset, column)
    elif args.dataset:
        target = f"Dataset '{args.dataset}'"
        node_id = f"dataset:{args.dataset}"
        affected_nodes = analyzer.get_impact_dataset(args.dataset)
    elif args.file:
        target = f"File '{args.file}'"
        node_id = f"file:{args.file}"
        affected_nodes = analyzer.get_impact_file(args.file)

    if graph.get_node(node_id) is None:
        print(f"Error: {target} is not in this config's lineage graph.")
        if args.column:
            # Say *why*, because the obvious reading is wrong. A column that
            # genuinely exists in the data and is genuinely checked still gets
            # this message: the builder adds column nodes only for sources that
            # list `cols:` explicitly, so a source reading every column
            # contributes none. Without this line the user is told their real
            # column is not in the graph and given nowhere to go - the same
            # half-an-error finding 468 records for `heldtospec init`.
            print(
                "  Columns enter the lineage graph only from a source that "
                "lists them explicitly.\n"
                "  Add `cols: [...]` to the source's file entry, or use "
                "--dataset to analyse the whole dataset."
            )
        return ExitCode.CONFIG_ERROR

    if not affected_nodes:
        print(f"No impact found for {target}.")
        return ExitCode.SUCCESS

    print(f"Impact Analysis for {target}:")
    print(f"Found {len(affected_nodes)} affected nodes:")

    # Group by type
    by_type: dict[NodeType, list[Node]] = {}
    for node in affected_nodes:
        if node.type not in by_type:
            by_type[node.type] = []
        by_type[node.type].append(node)

    for ntype, nodes in by_type.items():
        print(f"\n[{ntype.value.upper()}]")
        for node in nodes:
            print(f"  - {node.label} ({node.id})")

    return ExitCode.SUCCESS


def _handle_deps(args: argparse.Namespace) -> int:
    config_paths = [Path(p) for p in args.config]
    loader = ConfigLoader()
    try:
        config = loader.load_configs(config_paths)
    except ConfigError as e:
        print(f"Error loading config: {e}")
        return ExitCode.CONFIG_ERROR

    builder = LineageBuilder(config)
    graph = builder.build()
    analyzer = ImpactAnalyzer(graph)

    # `--check` is required=True, so the old `if args.check:` guard was dead.
    check_id = f"check:{args.check}"
    if graph.get_node(check_id) is None:
        print(f"Error: no check named '{args.check}' in this config.")
        return ExitCode.CONFIG_ERROR

    deps = analyzer.get_dependencies(check_id)
    if not deps:
        print(f"No dependencies found for check '{args.check}'.")
        return ExitCode.SUCCESS

    print(f"Dependencies for Check '{args.check}':")
    for node in deps:
        print(f"  - [{node.type.value.upper()}] {node.label}")

    return ExitCode.SUCCESS


def _handle_validate(args: argparse.Namespace) -> int:
    config_paths = [Path(p) for p in args.config]
    loader = ConfigLoader()
    try:
        config = loader.load_configs(config_paths)
    except ConfigError as e:
        print(f"Error loading config: {e}")
        return ExitCode.CONFIG_ERROR

    builder = LineageBuilder(config)
    graph = builder.build()
    analyzer = ImpactAnalyzer(graph)

    # Loaded exactly the way a run loads them - `current_config` is what picks
    # up a config's own metric packages - so validate sees the same metric
    # universe the run will, and a custom metric is not reported as unknown.
    discover_and_load_all_metrics(current_config=config)
    issues = analyzer.validate(known_metrics=set(get_all_metrics()))
    if not issues:
        print("Lineage validation passed. No issues found.")
        return ExitCode.SUCCESS

    print(f"Found {len(issues)} issues:")
    for issue in issues:
        print(f"[{issue.severity.upper()}] {issue.message}")

    return ExitCode.CONFIG_ERROR
