"""dbt integration utilities - export Lydite configs to dbt format."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

from ..config import RootConfig
from ..config.models import AnalysisTask, ParameterizedMetric
from ..log import logger

if TYPE_CHECKING:
    from argparse import Namespace


class DbtExporter:
    """Export Lydite config to dbt schema.yml format.

    The mapping table below used to name six metrics - `column_not_null`,
    `not_null`, `column_unique`, `unique`, `column_accepted_values`,
    `accepted_values` - and **none of them is a lydite metric**. All 82
    registered metrics were therefore unmappable, so every export produced
    `models: []` and exited 0. The names below are the real ones.

    Two of the mappings are deliberately approximate, because lydite measures
    where dbt asserts: `column_null_percentage` and
    `column_uniqueness_percentage` are percentages carrying a threshold, while
    dbt's `not_null` and `unique` are absolute. Exporting them as the dbt
    tests is the useful reading (a threshold of 0% nulls / 100% unique is the
    common case), but it does not carry a non-default threshold across.
    """

    #: Lydite metric name -> dbt test name. Keys are verified against the
    #: registry by the test suite, so a renamed metric fails there rather than
    #: silently dropping out of exports.
    SIMPLE_MAPPINGS: dict[str, str] = {
        "column_null_percentage": "not_null",
        "column_uniqueness_percentage": "unique",
        "unique_key_check": "unique",
        "primary_key_valid": "unique",
    }

    #: Metrics that become dbt's `accepted_values` test.
    ACCEPTED_VALUES_METRICS: frozenset[str] = frozenset(
        {"allowed_values", "enum_check"}
    )

    def __init__(self, config: RootConfig, dbt_version: int = 2):
        """Initialize the exporter.

        Args:
            config: Lydite configuration to export
            dbt_version: dbt schema version (1 or 2)
        """
        self.config = config
        self.dbt_version = dbt_version
        self.unmapped_metrics: list[dict[str, Any]] = []

    def export(self) -> dict[str, Any]:
        """Generate dbt schema.yml structure.

        Returns:
            Dictionary representing dbt schema.yml format
        """
        models = []

        for task in self.config.analysis_tasks:
            model = self._export_task(task)
            if model:
                models.append(model)

        schema: dict[str, Any] = {
            "version": self.dbt_version,
            "models": models,
        }

        if self.unmapped_metrics:
            logger.warning(
                "Found %d unmappable metric(s); they are listed in a comment at "
                "the top of %s.",
                len(self.unmapped_metrics),
                "the exported file",
            )

        return schema

    def unmapped_comment(self) -> str:
        """A YAML comment block naming every check that did not survive export.

        The exported file is the durable artefact - it gets committed into a dbt
        project and read months later - and it silently omitted whatever could
        not be mapped. A column whose every metric was unmappable disappeared
        from the schema entirely, with no trace that it had ever been asked for.

        The warning said "See output comments for details" and the code beneath
        it said `# Could add comments to YAML in future enhancement`, so the
        message pointed at something that was never written. The details existed
        the whole time in `unmapped_metrics`, logged only at DEBUG.
        """
        if not self.unmapped_metrics:
            return ""

        lines = [
            "# Exported by Lydite.",
            f"# {len(self.unmapped_metrics)} check(s) had no dbt equivalent and are "
            "NOT represented below.",
            "# They are still enforced by Lydite itself; dbt will not check them.",
        ]
        for entry in sorted(
            self.unmapped_metrics, key=lambda m: (str(m["column"]), str(m["metric"]))
        ):
            lines.append(f"#   - {entry['column']}: {entry['metric']}")
        return "\n".join(lines) + "\n"

    def _export_task(self, task: AnalysisTask) -> dict[str, Any] | None:
        """Export a single analysis task as a dbt model.

        Args:
            task: Analysis task to export

        Returns:
            Dictionary representing a dbt model with tests
        """
        model: dict[str, Any] = {
            "name": task.data_source_name,  # Use source name as table name
            "description": f"Exported from Lydite task: {task.name}",
        }

        columns = []

        # Process column-level metrics
        if task.column_metrics:
            for col_rule in task.column_metrics:
                for column_name in col_rule.cols:
                    column_tests = self._export_column_metrics(
                        col_rule.metrics, column_name
                    )
                    if column_tests:
                        columns.append(
                            {
                                "name": column_name,
                                "tests": column_tests,
                            }
                        )

        if columns:
            model["columns"] = columns

        return model if columns else None

    def _export_column_metrics(
        self, metrics: list[str | ParameterizedMetric], column_name: str
    ) -> list[dict[str, Any] | str]:
        """Convert Lydite column metrics to dbt tests.

        Args:
            metrics: List of metric names or parameterized metrics
            column_name: Name of column being tested

        Returns:
            List of dbt test definitions
        """
        dbt_tests: list[dict[str, Any] | str] = []

        for metric in metrics:
            if isinstance(metric, str):
                # Simple metric name
                test = self._map_metric_to_dbt_test(metric, {})
                if test:
                    dbt_tests.append(test)
                else:
                    self._record_unmapped(metric, column_name, {})
            else:
                # Parameterized metric
                test = self._map_metric_to_dbt_test(
                    metric.name, metric.parameters or {}
                )
                if test:
                    dbt_tests.append(test)
                else:
                    self._record_unmapped(
                        metric.name, column_name, metric.parameters or {}
                    )

        return dbt_tests

    def _map_metric_to_dbt_test(
        self, metric_name: str, params: dict[str, Any]
    ) -> dict[str, Any] | str | None:
        """Map Lydite metric to dbt test.

        Args:
            metric_name: Name of the Lydite metric
            params: Parameters for the metric

        Returns:
            dbt test definition (string or dict), or None if unmappable
        """
        if metric_name in self.SIMPLE_MAPPINGS:
            return self.SIMPLE_MAPPINGS[metric_name]

        if metric_name in self.ACCEPTED_VALUES_METRICS:
            # Lydite spells the list `allowed_values`; `values` is dbt's name
            # and is accepted here too for custom metrics.
            values = params.get("allowed_values", params.get("values"))
            if values is not None:
                return {"accepted_values": {"values": values}}

        # Unmappable. dbt has no equivalent for most of lydite's metrics -
        # distributional checks, freshness, cross-table joins - which is
        # expected. What is not expected is mapping *nothing*, so
        # `export_dbt_command` now treats that as a failure.
        return None

    def _record_unmapped(
        self, metric_name: str, column_name: str, params: dict[str, Any]
    ) -> None:
        """Record an unmapped metric for logging.

        Args:
            metric_name: Name of the unmappable metric
            column_name: Column the metric was applied to
            params: Parameters for the metric
        """
        self.unmapped_metrics.append(
            {
                "metric": metric_name,
                "column": column_name,
                "params": params,
            }
        )
        logger.debug(
            f"Cannot map Lydite metric '{metric_name}' on column "
            f"'{column_name}' to dbt test (params: {params})"
        )


def export_dbt_command(
    config_path: Path,
    output_path: Path,
    dbt_version: int = 2,
    source_filter: str | None = None,
) -> int:
    """CLI entrypoint for dbt export.

    Args:
        config_path: Path to Lydite config file
        output_path: Path to write dbt schema.yml
        dbt_version: dbt schema version (1 or 2)
        source_filter: Optional filter to specific source name

    Returns:
        Exit code (0 = success)
    """
    from .config_loader import load_configs_from_paths

    # Load config
    try:
        cfg = load_configs_from_paths([config_path])
    except Exception as e:
        logger.error(f"Failed to load config: {e}")
        return 1

    # Apply source filter if provided.
    #
    # This read `cfg.tasks` and `t.source`; the fields are `analysis_tasks`
    # and `data_source_name`, so `--source` raised AttributeError every time.
    if source_filter:
        original_count = len(cfg.analysis_tasks)
        cfg.analysis_tasks = [
            t for t in cfg.analysis_tasks if t.data_source_name == source_filter
        ]
        logger.info(
            f"Filtered to source '{source_filter}': "
            f"{len(cfg.analysis_tasks)}/{original_count} tasks"
        )

        if not cfg.analysis_tasks:
            logger.error(f"No tasks found for source '{source_filter}'")
            return 1

    # Create exporter
    exporter = DbtExporter(cfg, dbt_version=dbt_version)

    # Export to dbt format
    schema = exporter.export()

    # Writing an empty schema is not a successful export. Every metric in the
    # config being unmappable used to produce `models: []` and exit 0, which
    # is how this command shipped without ever exporting a single test.
    if not schema.get("models"):
        if exporter.unmapped_metrics:
            names = sorted({m["metric"] for m in exporter.unmapped_metrics})
            logger.error(
                "No metric in this config maps to a dbt test, so nothing was "
                "exported. Unmapped: %s",
                ", ".join(names),
            )
        else:
            logger.error(
                "No column metrics found to export. dbt export reads "
                "`column_metrics`; table-level `checks` have no dbt equivalent."
            )
        return 1

    # Write output
    try:
        with open(output_path, "w") as f:
            f.write(exporter.unmapped_comment())
            yaml.dump(
                schema,
                f,
                sort_keys=False,
                default_flow_style=False,
                allow_unicode=True,
            )
        logger.info(f"Exported dbt schema to {output_path}")
        logger.info(f"Generated {len(schema.get('models', []))} models with dbt tests")
        return 0
    except Exception as e:
        logger.error(f"Failed to write output: {e}")
        return 1


def handle_export_dbt_command(args: Namespace) -> int:
    """Handle export-dbt subcommand from CLI args.

    Args:
        args: Parsed CLI arguments

    Returns:
        Exit code
    """
    return export_dbt_command(
        config_path=args.config,
        output_path=args.output,
        dbt_version=args.dbt_version,
        source_filter=args.source,
    )


def register_export_dbt_commands(subparsers: argparse._SubParsersAction) -> None:
    """Register export-dbt subcommand.

    Args:
        subparsers: argparse subparsers object
    """
    export_dbt = subparsers.add_parser(
        "export-dbt",
        help="Export Lydite config to dbt schema.yml format",
        description="Export Lydite validation configurations to dbt-compatible schema.yml format",
    )
    export_dbt.add_argument(
        "-c",
        "--config",
        type=Path,
        required=True,
        help="Path to Lydite config file",
    )
    export_dbt.add_argument(
        "-o",
        "--output",
        type=Path,
        required=True,
        help="Path to write dbt schema.yml output",
    )
    export_dbt.add_argument(
        "--dbt-version",
        type=int,
        default=2,
        choices=[1, 2],
        help="dbt schema version (default: 2)",
    )
    export_dbt.add_argument(
        "--source",
        type=str,
        default=None,
        help="Filter to specific source name",
    )
    export_dbt.set_defaults(func=handle_export_dbt_command)
