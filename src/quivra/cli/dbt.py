"""dbt integration utilities - export Quivra configs to dbt format."""

from pathlib import Path
from typing import Any

import yaml

from ..config import RootConfig
from ..config.models import AnalysisTask, ColumnMetricRule, ParameterizedMetric
from ..log import logger


class DbtExporter:
    """Export Quivra config to dbt schema.yml format."""

    def __init__(self, config: RootConfig, dbt_version: int = 2):
        """Initialize the exporter.

        Args:
            config: Quivra configuration to export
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

        # Add warning comments if unmapped metrics found
        if self.unmapped_metrics:
            logger.warning(
                f"Found {len(self.unmapped_metrics)} unmappable metrics. "
                "See output comments for details."
            )
            # Could add comments to YAML in future enhancement

        return schema

    def _export_task(self, task: AnalysisTask) -> dict[str, Any] | None:
        """Export a single analysis task as a dbt model.

        Args:
            task: Analysis task to export

        Returns:
            Dictionary representing a dbt model with tests
        """
        model: dict[str, Any] = {
            "name": task.data_source_name,  # Use source name as table name
            "description": f"Exported from Quivra task: {task.name}",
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
        """Convert Quivra column metrics to dbt tests.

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
        """Map Quivra metric to dbt test.

        Args:
            metric_name: Name of the Quivra metric
            params: Parameters for the metric

        Returns:
            dbt test definition (string or dict), or None if unmappable
        """
        # Direct 1:1 mappings
        simple_mappings = {
            "column_not_null": "not_null",
            "not_null": "not_null",
            "column_unique": "unique",
            "unique": "unique",
        }

        if metric_name in simple_mappings:
            return simple_mappings[metric_name]

        # Parameterized mappings
        if metric_name == "column_accepted_values" and "values" in params:
            return {"accepted_values": {"values": params["values"]}}

        if metric_name == "accepted_values" and "values" in params:
            return {"accepted_values": {"values": params["values"]}}

        # Could add more mappings:
        # - regex_match → custom dbt macro
        # - range checks → dbt-utils.expression_is_true
        # - etc.

        # Unmappable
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
            f"Cannot map Quivra metric '{metric_name}' on column "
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
        config_path: Path to Quivra config file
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

    # Apply source filter if provided
    if source_filter:
        original_count = len(cfg.tasks)
        cfg.tasks = [t for t in cfg.tasks if t.source == source_filter]
        logger.info(
            f"Filtered to source '{source_filter}': "
            f"{len(cfg.tasks)}/{original_count} tasks"
        )

        if not cfg.tasks:
            logger.warning(f"No tasks found for source '{source_filter}'")
            return 1

    # Create exporter
    exporter = DbtExporter(cfg, dbt_version=dbt_version)

    # Export to dbt format
    schema = exporter.export()

    # Write output
    try:
        with open(output_path, "w") as f:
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


def handle_export_dbt_command(args) -> int:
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


def register_export_dbt_commands(subparsers) -> None:
    """Register export-dbt subcommand.

    Args:
        subparsers: argparse subparsers object
    """
    export_dbt = subparsers.add_parser(
        "export-dbt",
        help="Export Quivra config to dbt schema.yml format",
        description="Export Quivra validation configurations to dbt-compatible schema.yml format",
    )
    export_dbt.add_argument(
        "-c",
        "--config",
        type=Path,
        required=True,
        help="Path to Quivra config file",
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
