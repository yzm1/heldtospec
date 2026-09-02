from typing import Any

from heldtospec.config.models import (
    ParameterizedMetric,
    RootConfig,
    ThresholdRule,
)
from heldtospec.errors import ConfigError
from heldtospec.generate.models import (
    ColumnSpec,
    DataType,
    DistributionType,
    GenerationPlan,
    TableSpec,
)

#: Metrics whose presence on a column means the column holds numbers.
#:
#: These names used to be `mean`, `std`, `sum`, `min`, `max` and `unique` -
#: none of which is a metric heldtospec has. The real names are all prefixed, so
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

#: Metrics whose presence on a column means the column holds timestamps.
#:
#: Without these the planner could only ever emit two of the seven declared
#: `DataType`s - STRING and FLOAT - so `BooleanGenerator` and
#: `TemporalGenerator` were unreachable from a config and a column obviously
#: named `created_at` generated as random alphanumeric text:
#:
#:     id          amount       is_active      created_at
#:     str         f64          str            str
#:     C9YfZmm3    -749.391305  u0OSEVNnBWE    SrYylcm
#:
#: `date_format_consistency` is deliberately absent: it checks that date
#: *strings* share a format, and its own docstring says a non-String column is
#: skipped. Planning it as a timestamp would defeat the check it belongs to.
TEMPORAL_METRICS = frozenset(
    {
        "future_date_check",
        "timestamp_ordering",
        "duplicate_timestamps",
        "freshness_check",
        "data_age_hours",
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


def _reject_unsatisfiable_bounds(spec: ColumnSpec) -> None:
    """Refuse a column whose thresholds no value can satisfy.

    `column_min: {min: 900}` with `column_max: {max: 100}` asks for a column
    whose smallest value is at least 900 and whose largest is at most 100.
    Nothing satisfies that, and `generate` used to produce data anyway and exit
    0 -- so the next command, validating what had just been written, failed
    with a threshold violation and no hint that the config, not the generator,
    was at fault.

    Refusing is the useful answer. The whole promise of `generate` is that its
    output passes the config it came from, and here no output can.
    """
    low, high = spec.min_value, spec.max_value
    if low is None or high is None:
        return
    # Both numeric, or both strings. A numeric bound against a string one is
    # not an unsatisfiable range, it is a config confusion of a different kind,
    # and guessing at its meaning here would report the wrong problem.
    numeric = (int, float)
    comparable = (
        isinstance(low, numeric)
        and isinstance(high, numeric)
        or isinstance(low, str)
        and isinstance(high, str)
    )
    if not comparable or low <= high:  # type: ignore[operator]
        return
    raise ConfigError(
        f"Column '{spec.name}' has thresholds no data can satisfy: its minimum "
        f"must be at least {spec.min_value} and its maximum at most "
        f"{spec.max_value}. Generating would produce data that fails this very "
        f"config. Widen one of the two bounds."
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
        cols: set[str] = set()
        for task in self.config.analysis_tasks:
            if task.data_source_name == dataset_name:
                if task.columns:
                    cols.update(task.columns.keys())
                for rule in task.column_metrics:
                    cols.update(rule.cols)
        return sorted(list(cols))

    #: Polars dtype names, as `schema_match` records them, mapped to what the
    #: generator can emit. Prefixes are matched so `Int8`..`Int64`, `UInt*` and
    #: `Float32/64` all resolve without listing every width.
    _DECLARED_TYPES: tuple[tuple[str, DataType], ...] = (
        ("datetime", DataType.DATETIME),
        ("date", DataType.DATE),
        ("bool", DataType.BOOLEAN),
        ("float", DataType.FLOAT),
        ("decimal", DataType.FLOAT),
        ("int", DataType.INTEGER),
        ("uint", DataType.INTEGER),
        ("utf8", DataType.STRING),
        ("string", DataType.STRING),
    )

    def _declared_type(self, dataset_name: str, column_name: str) -> DataType | None:
        """The dtype a `schema_match` check states for this column, if any.

        The planner otherwise infers a column's type from *which metrics* are
        attached to it - `column_mean` implies a number, and so on. That is a
        reasonable fallback and a poor substitute for a declaration: a column
        carrying only `column_null_percentage` and `column_uniqueness_percentage`
        matches no numeric metric and planned as a string, so `heldtospec generate`
        emitted values like `n3xu47sxet19wIf` for a column the same config
        declares `Int64`.

        `schema_match`'s `expected_schema` is the strongest type signal a config
        can carry - an explicit statement rather than an inference - and it was
        the one source not consulted. An explicit declaration wins over the
        metric-name heuristic.
        """
        for task in self.config.analysis_tasks:
            if task.data_source_name != dataset_name:
                continue
            for check in task.default_metrics or []:
                params = getattr(check, "parameters", None)
                if not isinstance(params, dict):
                    continue
                declared = params.get("expected_schema")
                if not isinstance(declared, dict):
                    continue
                raw = declared.get(column_name)
                if not isinstance(raw, str):
                    continue
                lowered = raw.strip().lower()
                for prefix, mapped in self._DECLARED_TYPES:
                    if lowered.startswith(prefix):
                        return mapped
        return None

    def _infer_column_spec(self, dataset_name: str, column_name: str) -> ColumnSpec:
        # An explicit `schema_match` declaration if there is one, otherwise the
        # metric-name heuristic below, otherwise String.
        declared = self._declared_type(dataset_name, column_name)
        spec = ColumnSpec(name=column_name, data_type=declared or DataType.STRING)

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
                for metric_name, threshold_rule in thresholds.items():
                    self._apply_threshold(spec, metric_name, threshold_rule)

        # An explicit `schema_match` beats every name-based guess above, and it
        # is re-applied once here rather than inside one of the three branches
        # so that it holds whichever of them a column was mentioned by.
        if declared is not None:
            spec.data_type = declared
        _reject_unsatisfiable_bounds(spec)
        return spec

    def _apply_metrics(self, spec: ColumnSpec, metrics: list[Any]) -> None:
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
                    # The declared set is the best evidence there is about the
                    # column's type - `[True, False]` is a boolean column and
                    # `[1, 2, 3]` an integer one, whatever the metrics say.
                    inferred = self._type_of(params["values"])
                    if inferred is not None:
                        spec.data_type = inferred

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

            # `range_check` is the bounded-numeric metric heldtospec actually
            # registers (`params = min, max`), and the one `heldtospec infer` emits.
            # Only `value_range` was handled above - which registers no
            # parameters at all - so the bounds a generated config declared were
            # read by nothing, and `heldtospec generate` produced values far outside
            # them: `amount` bounded to [-3.9, 54.9] came back as -77.9 and
            # 471.3. The same shape as the dead `NUMERIC_METRICS` names this
            # module already records fixing.
            if name == "range_check":
                if params.get("min") is not None:
                    spec.min_value = params["min"]
                if params.get("max") is not None:
                    spec.max_value = params["max"]
                if spec.data_type == DataType.STRING:
                    spec.data_type = DataType.FLOAT

            if name in UNIQUENESS_METRICS:
                spec.unique = True

            # Only upgrade if not already set to something specific - the same
            # rule the numeric upgrade below follows.
            if name in TEMPORAL_METRICS and spec.data_type == DataType.STRING:
                spec.data_type = DataType.DATETIME

            # Only upgrade if not already set to something specific.
            if name in NUMERIC_METRICS and spec.data_type == DataType.STRING:
                spec.data_type = DataType.FLOAT

    @staticmethod
    def _type_of(values: list[Any]) -> DataType | None:
        """Infer a column type from the values it is allowed to hold.

        `bool` is checked before `int` because it is a subclass of one.
        """
        if not values:
            return None
        if all(isinstance(v, bool) for v in values):
            return DataType.BOOLEAN
        if all(isinstance(v, int) and not isinstance(v, bool) for v in values):
            return DataType.INTEGER
        if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values):
            return DataType.FLOAT
        return DataType.STRING

    def _apply_threshold(
        self, spec: ColumnSpec, metric_name: str, rule: ThresholdRule
    ) -> None:
        # `eq` was read for neither bound, so a config asking for
        # `column_min: {eq: 42}` and `column_max: {eq: 42}` generated values
        # spanning -964 to 948 -- data that fails the very config it was
        # generated from, against a claim that it satisfies it.
        #
        # `min(col) == V` means the lower bound is exactly V, and
        # `max(col) == V` the upper; pinning both to the same value collapses
        # the range so every row is V, which is what that pair asks for.
        if metric_name == "column_min":
            lower = rule.min if rule.min is not None else rule.eq
            if lower is not None:  # min(col) >= lower
                spec.min_value = lower
                if spec.data_type == DataType.STRING:
                    spec.data_type = DataType.FLOAT
        if metric_name == "column_max":
            upper = rule.max if rule.max is not None else rule.eq
            if upper is not None:  # max(col) <= upper
                spec.max_value = upper
                if spec.data_type == DataType.STRING:
                    spec.data_type = DataType.FLOAT
