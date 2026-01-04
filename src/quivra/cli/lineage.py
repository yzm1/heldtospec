import argparse
from pathlib import Path

from quivra.config.loader import ConfigLoader
from quivra.errors import ConfigError
from quivra.lineage.builder import LineageBuilder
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


def handle_lineage_command(args):
    if args.lineage_command == "show":
        _handle_show(args)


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
