"""dbt integration utilities - export HeldToSpec configs to dbt format."""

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


def _describe_threshold(configured: Any, bound: str, actual: Any) -> str:
    """Render the configured bound for a human reading a comment in a file.

    The raw model went in here, so a `min: 40.0` rule printed as
    `min=40.0 max=None eq=None` -- three fields to say one thing, two of them
    noise.
    """
    if configured is None:
        return "no threshold"
    if actual is None:
        return f"a threshold, but no {bound}"
    return f"{bound}: {actual}"


class DbtExporter:
    """Export HeldToSpec config to dbt schema.yml format.

    The mapping table below used to name six metrics - `column_not_null`,
    `not_null`, `column_unique`, `unique`, `column_accepted_values`,
    `accepted_values` - and **none of them is a heldtospec metric**. All 82
    registered metrics were therefore unmappable, so every export produced
    `models: []` and exited 0. The names below are the real ones.

    Two of the mappings are deliberately approximate, because heldtospec measures
    where dbt asserts: `column_null_percentage` and
    `column_uniqueness_percentage` are percentages carrying a threshold, while
    dbt's `not_null` and `unique` are absolute. Exporting them as the dbt
    tests is the useful reading (a threshold of 0% nulls / 100% unique is the
    common case), but it does not carry a non-default threshold across.
    """

    #: HeldToSpec metric name -> dbt test name. Keys are verified against the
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
            config: HeldToSpec configuration to export
            dbt_version: dbt schema version (1 or 2)
        """
        self.config = config
        self.dbt_version = dbt_version
        self.unmapped_metrics: list[dict[str, Any]] = []
        self.approximated_metrics: list[dict[str, Any]] = []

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

        if self.approximated_metrics:
            logger.warning(
                "%d check(s) exported as a stricter dbt test than configured; "
                "they are listed in a comment at the top of the exported file.",
                len(self.approximated_metrics),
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
            "# Exported by HeldToSpec.",
            f"# {len(self.unmapped_metrics)} check(s) had no dbt equivalent and are "
            "NOT represented below.",
            "# They are still enforced by HeldToSpec itself; dbt will not check them.",
        ]
        for entry in sorted(
            self.unmapped_metrics, key=lambda m: (str(m["column"]), str(m["metric"]))
        ):
            lines.append(f"#   - {entry['column']}: {entry['metric']}")
        return "\n".join(lines) + "\n"

    def approximation_comment(self) -> str:
        """A YAML comment block naming every threshold dbt cannot express.

        Without this the export was silently stricter than its source: a
        `min: 90.0` uniqueness check became a dbt `unique` test, so data at
        95% passed heldtospec and failed dbt with nothing to explain the
        disagreement.
        """
        if not self.approximated_metrics:
            return ""

        lines = [
            f"# {len(self.approximated_metrics)} check(s) are exported as a "
            "STRICTER dbt test than configured.",
            "# dbt's not_null and unique are absolute; heldtospec's are percentages "
            "with a threshold,",
            "# and dbt has no equivalent for a partial one. Data that passes "
            "heldtospec may fail dbt here.",
        ]
        for entry in sorted(
            self.approximated_metrics,
            key=lambda m: (str(m["column"]), str(m["metric"])),
        ):
            lines.append(
                f"#   - {entry['column']}: {entry['metric']} "
                f"configured {entry['configured']}, exported as "
                f"'{entry['test']}' (exact only at {entry['exact']})"
            )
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
            "description": f"Exported from HeldToSpec task: {task.name}",
        }

        columns = []

        # Process column-level metrics
        if task.column_metrics:
            for col_rule in task.column_metrics:
                for column_name in col_rule.cols:
                    column_tests = self._export_column_metrics(
                        col_rule.metrics,
                        column_name,
                        self._thresholds_for(task, column_name),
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

    @staticmethod
    def _thresholds_for(task: Any, column_name: str) -> dict[str, Any]:
        """Thresholds in force for one column: task-level, then column-level.

        Only `task.thresholds` was consulted, so `column_thresholds` -- the
        form CONFIG_REFERENCE.md documents for per-column rules -- was invisible
        here. Two configs with identical meaning produced opposite output: a
        task-level `min: 100.0` exported a dbt `unique` test silently, because
        it translates exactly, while the same bound under `column_thresholds`
        was reported as "configured None ... exported as 'unique'", warning
        that the export is stricter than the config when it is not.

        The warning it produced was also missing the number that makes it
        useful: a genuinely loose `min: 40.0` also read as "configured None",
        so the reader could not see what had been asked for.

        Column-level wins over task-level, which is the precedence the
        evaluator applies.
        """
        merged = dict(task.thresholds or {})
        merged.update((task.column_thresholds or {}).get(column_name) or {})
        return merged

    def _export_column_metrics(
        self,
        metrics: list[str | ParameterizedMetric],
        column_name: str,
        thresholds: dict[str, Any],
    ) -> list[dict[str, Any] | str]:
        """Convert HeldToSpec column metrics to dbt tests.

        Args:
            metrics: List of metric names or parameterized metrics
            column_name: Name of column being tested

        Returns:
            List of dbt test definitions
        """
        dbt_tests: list[dict[str, Any] | str] = []

        for metric in metrics:
            name = metric if isinstance(metric, str) else metric.name
            params = {} if isinstance(metric, str) else (metric.parameters or {})
            test = self._map_metric_to_dbt_test(name, params)
            if test:
                dbt_tests.append(test)
                self._record_approximation(name, column_name, thresholds, test)
            else:
                self._record_unmapped(name, column_name, params)

        return dbt_tests

    #: Metric -> the threshold that makes its dbt test an exact translation.
    #: `not_null` and `unique` are absolute; these percentages are not, so any
    #: other threshold is exported as something stronger than it asks for.
    ABSOLUTE_EQUIVALENTS: dict[str, tuple[str, float]] = {
        "column_null_percentage": ("max", 0.0),
        "column_uniqueness_percentage": ("min", 100.0),
    }

    def _record_approximation(
        self,
        metric_name: str,
        column_name: str,
        thresholds: dict[str, Any],
        test: dict[str, Any] | str,
    ) -> None:
        """Note a threshold the dbt test does not carry across.

        The class docstring calls these mappings deliberately approximate, and
        they are: dbt has no "90% unique" test, so exporting `unique` is the
        useful reading. What was missing is saying so. A config asking for
        `min: 90.0` produced a dbt `unique` test with no indication that the
        exported suite is stricter than the config it came from -- data at 95%
        passes heldtospec and fails dbt, which reads as the two disagreeing.

        Only a non-absolute threshold is recorded. The common case, 0% nulls
        or 100% unique, translates exactly and says nothing.
        """
        equivalent = self.ABSOLUTE_EQUIVALENTS.get(metric_name)
        if equivalent is None:
            return
        bound, exact = equivalent
        configured = (thresholds or {}).get(metric_name)
        # A ThresholdRule model, not a mapping: `.get(bound)` silently missed
        # every exact threshold and flagged them all as approximate.
        actual = getattr(configured, bound, None)
        if actual is None and isinstance(configured, dict):
            actual = configured.get(bound)
        if actual == exact:
            return

        self.approximated_metrics.append(
            {
                "metric": metric_name,
                "column": column_name,
                "test": test,
                "configured": _describe_threshold(configured, bound, actual),
                "exact": f"{bound}: {exact}",
            }
        )

    def _map_metric_to_dbt_test(
        self, metric_name: str, params: dict[str, Any]
    ) -> dict[str, Any] | str | None:
        """Map HeldToSpec metric to dbt test.

        Args:
            metric_name: Name of the HeldToSpec metric
            params: Parameters for the metric

        Returns:
            dbt test definition (string or dict), or None if unmappable
        """
        if metric_name in self.SIMPLE_MAPPINGS:
            return self.SIMPLE_MAPPINGS[metric_name]

        if metric_name in self.ACCEPTED_VALUES_METRICS:
            # HeldToSpec spells the list `allowed_values`; `values` is dbt's name
            # and is accepted here too for custom metrics.
            values = params.get("allowed_values", params.get("values"))
            if values is not None:
                return {"accepted_values": {"values": values}}

        # Unmappable. dbt has no equivalent for most of heldtospec's metrics -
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
            f"Cannot map HeldToSpec metric '{metric_name}' on column "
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
        config_path: Path to HeldToSpec config file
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
            f.write(exporter.approximation_comment())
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
        help="Export HeldToSpec config to dbt schema.yml format",
        description="Export HeldToSpec validation configurations to dbt-compatible schema.yml format",
    )
    export_dbt.add_argument(
        "-c",
        "--config",
        type=Path,
        required=True,
        help="Path to HeldToSpec config file",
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
