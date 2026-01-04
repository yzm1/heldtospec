import argparse
from pathlib import Path

from quivra.config.loader import ConfigLoader
from quivra.errors import ConfigError
from quivra.lineage.analyzer import ImpactAnalyzer
from quivra.lineage.builder import LineageBuilder
from quivra.lineage.models import NodeType
from quivra.lineage.renderers.dot import DotRenderer
from quivra.lineage.renderers.mermaid import MermaidRenderer


def register_lineage_commands(subparsers):
    lineage_parser = subparsers.add_parser(
        "lineage", help="Lineage and impact analysis"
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


def handle_lineage_command(args):
    if args.lineage_command == "show":
        _handle_show(args)
    elif args.lineage_command == "impact":
        _handle_impact(args)
    elif args.lineage_command == "deps":
        _handle_deps(args)
    elif args.lineage_command == "validate":
        _handle_validate(args)


def _handle_show(args):
    config_paths = [Path(p) for p in args.config]
    loader = ConfigLoader()
    try:
        config = loader.load_configs(config_paths)
    except ConfigError as e:
        print(f"Error loading config: {e}")
        return

    builder = LineageBuilder(config)
    graph = builder.build()

    if args.format == "mermaid":
        renderer = MermaidRenderer(graph)
        print(renderer.render(orientation=args.orientation))
    elif args.format == "dot":
        renderer = DotRenderer(graph)
        print(renderer.render(rankdir=args.orientation))


def _handle_impact(args):
    config_paths = [Path(p) for p in args.config]
    loader = ConfigLoader()
    try:
        config = loader.load_configs(config_paths)
    except ConfigError as e:
        print(f"Error loading config: {e}")
        return

    builder = LineageBuilder(config)
    graph = builder.build()
    analyzer = ImpactAnalyzer(graph)

    affected_nodes = []
    target = ""

    if args.column:
        if "." not in args.column:
            print("Error: Column must be specified as 'dataset.column'")
            return
        dataset, column = args.column.split(".", 1)
        target = f"Column '{args.column}'"
        affected_nodes = analyzer.get_impact_column(dataset, column)
    elif args.dataset:
        target = f"Dataset '{args.dataset}'"
        affected_nodes = analyzer.get_impact_dataset(args.dataset)
    elif args.file:
        target = f"File '{args.file}'"
        affected_nodes = analyzer.get_impact_file(args.file)

    if not affected_nodes:
        print(f"No impact found for {target}.")
        return

    print(f"Impact Analysis for {target}:")
    print(f"Found {len(affected_nodes)} affected nodes:")

    # Group by type
    by_type = {}
    for node in affected_nodes:
        if node.type not in by_type:
            by_type[node.type] = []
        by_type[node.type].append(node)

    for ntype, nodes in by_type.items():
        print(f"\n[{ntype.value.upper()}]")
        for node in nodes:
            print(f"  - {node.label} ({node.id})")


def _handle_deps(args):
    config_paths = [Path(p) for p in args.config]
    loader = ConfigLoader()
    try:
        config = loader.load_configs(config_paths)
    except ConfigError as e:
        print(f"Error loading config: {e}")
        return

    builder = LineageBuilder(config)
    graph = builder.build()
    analyzer = ImpactAnalyzer(graph)

    if args.check:
        check_id = f"check:{args.check}"
        deps = analyzer.get_dependencies(check_id)
        if not deps:
            print(f"No dependencies found for check '{args.check}'.")
            return

        print(f"Dependencies for Check '{args.check}':")
        for node in deps:
            print(f"  - [{node.type.value.upper()}] {node.label}")


def _handle_validate(args):
    config_paths = [Path(p) for p in args.config]
    loader = ConfigLoader()
    try:
        config = loader.load_configs(config_paths)
    except ConfigError as e:
        print(f"Error loading config: {e}")
        return

    builder = LineageBuilder(config)
    graph = builder.build()
    analyzer = ImpactAnalyzer(graph)

    issues = analyzer.validate()
    if not issues:
        print("Lineage validation passed. No issues found.")
        return

    print(f"Found {len(issues)} issues:")
    for issue in issues:
        print(f"[{issue.severity.upper()}] {issue.message}")
