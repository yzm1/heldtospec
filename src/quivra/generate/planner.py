from typing import Any, Dict, List, Optional

from quivra.config.models import (
    AnalysisTask,
    ParameterizedMetric,
    RootConfig,
    ThresholdRule,
)
from quivra.generate.models import (
    ColumnSpec,
    DataType,
    DistributionType,
    GenerationPlan,
    TableSpec,
)


class GenerationPlanner:
    def __init__(self, config: RootConfig):
        self.config = config

    def plan(
        self, row_counts: dict[str, int], seed: int | None = None
    ) -> GenerationPlan:
        tables = []

        for ds in self.config.data_sources:
            for file_source in ds.files:
                # Determine columns
                columns = []
                if file_source.cols and isinstance(file_source.cols, list):
                    for col_name in file_source.cols:
                        col_spec = self._infer_column_spec(ds.name, col_name)
                        columns.append(col_spec)
                else:
                    # If cols is "All" or not specified, we can't generate without schema.
                    # We might need to look at checks to find mentioned columns.
                    # For now, assume explicit columns or fail/warn.
                    # Or we can look at AnalysisTasks for this dataset and collect columns.
                    mentioned_cols = self._collect_mentioned_columns(ds.name)
                    for col_name in mentioned_cols:
                        col_spec = self._infer_column_spec(ds.name, col_name)
                        columns.append(col_spec)

                if not columns:
                    # Skip if no columns found
                    continue

                count = row_counts.get(ds.name, 100)  # Default 100 rows

                tables.append(
                    TableSpec(
                        name=ds.name,  # Or file alias?
                        row_count=count,
                        columns=columns,
                        seed=seed,
                    )
                )

        return GenerationPlan(tables=tables, seed=seed)

    def _collect_mentioned_columns(self, dataset_name: str) -> list[str]:
        cols = set()
        for task in self.config.analysis_tasks:
            if task.data_source_name == dataset_name:
                if task.columns:
                    cols.update(task.columns.keys())
                for rule in task.column_metrics:
                    cols.update(rule.cols)
        return sorted(list(cols))

    def _infer_column_spec(self, dataset_name: str, column_name: str) -> ColumnSpec:
        # Default to String
        spec = ColumnSpec(name=column_name, data_type=DataType.STRING)

        # Iterate over tasks to find constraints
        for task in self.config.analysis_tasks:
            if task.data_source_name != dataset_name:
                continue

            # Check column_metrics
            for rule in task.column_metrics:
                if column_name in rule.cols:
                    self._apply_metrics(spec, rule.metrics)

            # Check columns dict
            if task.columns and column_name in task.columns:
                self._apply_metrics(spec, task.columns[column_name])
            # Check thresholds
            if task.column_thresholds and column_name in task.column_thresholds:
                thresholds = task.column_thresholds[column_name]
                for metric_name, rule in thresholds.items():
                    self._apply_threshold(spec, metric_name, rule)
        return spec

    def _apply_metrics(self, spec: ColumnSpec, metrics: list[Any]):
        for metric in metrics:
            name = metric
            params = {}
            if isinstance(metric, ParameterizedMetric):
                name = metric.name
                params = metric.parameters
            elif isinstance(
                metric, dict
            ):  # Handle dict from YAML if not parsed to model yet (should be)
                name = metric.get("name")
                params = metric.get("parameters", {})

            if name == "min":
                # We don't have the value here usually, unless it's a threshold?
                # Wait, 'min' metric calculates min. It doesn't enforce it unless there's a threshold.
                # But for generation, we want to generate valid data.
                # If there is a threshold "min >= 0", then we should generate >= 0.
                # But here we are looking at metrics.
                # The thresholds are in task.thresholds or task.column_thresholds.
                pass

            if name == "regex_match":
                if "pattern" in params:
                    spec.regex_pattern = params["pattern"]
                    spec.data_type = DataType.STRING

            if name == "allowed_values":
                if "values" in params:
                    spec.allowed_values = params["values"]
                    spec.distribution = DistributionType.CATEGORICAL

            if name == "unique":
                spec.unique = True

            # Infer type from metrics
            if name in ["mean", "std", "sum", "min", "max"]:
                if (
                    spec.data_type == DataType.STRING
                ):  # Only upgrade if not already set to something specific
                    spec.data_type = DataType.FLOAT  # Assume float for stats

    def _apply_threshold(self, spec: ColumnSpec, metric_name: str, rule: ThresholdRule):
        if metric_name == "min":
            if rule.min is not None:  # min(col) >= rule.min
                spec.min_value = rule.min
                if spec.data_type == DataType.STRING:
                    spec.data_type = DataType.FLOAT
        if metric_name == "max":
            if rule.max is not None:  # max(col) <= rule.max
                spec.max_value = rule.max
                if spec.data_type == DataType.STRING:
                    spec.data_type = DataType.FLOAT
