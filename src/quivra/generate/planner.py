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

#: Metrics whose presence on a column means the column holds numbers.
#:
#: These names used to be `mean`, `std`, `sum`, `min`, `max` and `unique` -
#: none of which is a metric quivra has. The real names are all prefixed, so
#: every one of those comparisons was dead, and a column carrying
#: `column_mean`/`column_min`/`column_max` plus numeric thresholds planned as:
#:
#:     amount   type=string   min=None max=None regex=None
#:
#: `tests/generate/test_planner.py` asserts every name below exists in the
#: registry, so this list cannot drift away from reality again in silence.
NUMERIC_METRICS = frozenset(
    {
        "column_mean",
        "column_stddev",
        "column_sum",
        "column_min",
        "column_max",
        "column_median",
        "column_percentile",
        "column_skewness",
        "column_kurtosis",
        "outlier_count",
        "percentile_bounds",
        "numeric_precision",
    }
)

#: Metrics whose presence on a column means its values must be distinct.
UNIQUENESS_METRICS = frozenset(
    {
        "column_uniqueness_percentage",
        "unique_key_check",
        "primary_key_valid",
    }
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

            if name == "regex_match":
                if "pattern" in params:
                    spec.regex_pattern = params["pattern"]
                    spec.data_type = DataType.STRING

            if name == "allowed_values":
                if "values" in params:
                    spec.allowed_values = params["values"]
                    spec.distribution = DistributionType.CATEGORICAL

            # `value_range` carries its own bounds, which is exactly what a
            # generator wants - and it is what contracts/mapper.py emits for a
            # column constraint.
            if name == "value_range":
                if params.get("min_value") is not None:
                    spec.min_value = params["min_value"]
                if params.get("max_value") is not None:
                    spec.max_value = params["max_value"]
                if spec.data_type == DataType.STRING:
                    spec.data_type = DataType.FLOAT

            if name in UNIQUENESS_METRICS:
                spec.unique = True

            # Only upgrade if not already set to something specific.
            if name in NUMERIC_METRICS and spec.data_type == DataType.STRING:
                spec.data_type = DataType.FLOAT

    def _apply_threshold(self, spec: ColumnSpec, metric_name: str, rule: ThresholdRule):
        if metric_name == "column_min":
            if rule.min is not None:  # min(col) >= rule.min
                spec.min_value = rule.min
                if spec.data_type == DataType.STRING:
                    spec.data_type = DataType.FLOAT
        if metric_name == "column_max":
            if rule.max is not None:  # max(col) <= rule.max
                spec.max_value = rule.max
                if spec.data_type == DataType.STRING:
                    spec.data_type = DataType.FLOAT
