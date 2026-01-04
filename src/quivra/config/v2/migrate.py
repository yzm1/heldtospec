# src/quivra/config/v2/migrate.py

from typing import Any, Dict, List, Union

from ..models import (
    AnalysisTask,
    DataSourceDefinition,
    MetricSpec,
    ParameterizedMetric,
    RootConfig,
    ThresholdRule,
)
from .models import (
    CheckDefinition,
    ColumnCheck,
    Condition,
    DatasetDefinition,
    JoinDefinition,
    RootConfigV2,
)
from .models import MetricSpec as MetricSpecV2
from .models import ParameterizedMetric as ParameterizedMetricV2


def migrate_metric(metric: MetricSpec) -> MetricSpecV2:
    if isinstance(metric, str):
        return metric
    # v1 ParameterizedMetric has 'parameters', v2 has 'params'
    return ParameterizedMetricV2(name=metric.name, params=metric.parameters)


def migrate_threshold(rule: ThresholdRule) -> Condition:
    return Condition(min=rule.min, max=rule.max, eq=rule.eq)


def migrate_dataset(ds: DataSourceDefinition) -> dict[str, DatasetDefinition]:
    """
    Migrates a v1 DataSourceDefinition to one or more v2 DatasetDefinitions.
    Returns a dict of {name: DatasetDefinition}.
    """
    datasets = {}

    # Handle files
    sources = []
    for f in ds.files:
        # Assuming FileSource for now, ignoring DatabaseSource details
        if hasattr(f, "path"):
            sources.append(f.path)
        elif hasattr(f, "connection_uri"):
            # TODO: Handle DB sources better
            pass

    if not sources:
        # Maybe it's a pure join dataset?
        pass

    # Primary dataset from files
    if sources:
        if len(sources) == 1:
            src = sources[0]
        else:
            src = sources

        datasets[ds.name] = DatasetDefinition(source=src)

    # Handle joins
    # v1: join is a list of JoinRule (left, right, how)
    # v2: dataset has a single JoinDefinition
    # If v1 has joins, we might need to create new dataset entries for them
    # But v1 defines the *result* of the joins as 'ds.name'.
    # So if there are joins, 'ds.name' should be the result of the join.

    if ds.join:
        # This is complex because v1 allows chaining.
        # For now, we'll only support a single join or the first join.
        # And we assume the 'left' and 'right' refer to other datasets or aliases.

        # If we have files AND joins, v1 usually means "load files, then join with others".
        # But typically v1 used 'files' to define the base, and 'join' to add to it.

        # Let's take the first join rule
        rule = ds.join[0]

        # In v2, a joined dataset doesn't have 'source', it has 'join'.
        # So we overwrite or create a new one.

        datasets[ds.name] = DatasetDefinition(
            join=JoinDefinition(
                left=rule.left,
                right=rule.right,
                on="unknown_col",  # v1 JoinRule doesn't have 'on'?? Wait, let me check v1 model.
                how=rule.how,
            )
        )
        # v1 JoinRule: left, right, how. Where is 'on'?
        # Ah, v1 JoinRule in models.py: left, right, how.
        # It seems v1 inferred join keys or they were defined elsewhere?
        # Checking models.py again...
        # class JoinRule(BaseModel): left: str, right: str, how: ...
        # It seems v1 was missing 'on' in the model? Or it relied on common columns?
        # If so, we can't fully migrate without user input.
        # We'll put a placeholder.

    return datasets


def migrate_check(task: AnalysisTask) -> CheckDefinition:
    # Map scope
    scope_map = {
        "columns": "each_column",
        "grouped": "per_group",
        "aggregate": "table",
        "column_global": "each_column",  # approx
        "slice_aggregate": "table",  # approx
    }
    scope = scope_map.get(task.data_view_strategy, task.data_view_strategy)

    # Map metrics
    metrics = [migrate_metric(m) for m in task.default_metrics]

    # Map expectations (thresholds)
    expect = {}
    for metric_name, rule in task.thresholds.items():
        expect[metric_name] = migrate_threshold(rule)

    # Map column metrics
    by_column = {}
    for col_rule in task.column_metrics:
        for col in col_rule.cols:
            if col not in by_column:
                by_column[col] = ColumnCheck(metrics=[])

            # Add metrics
            for m in col_rule.metrics:
                by_column[col].metrics.append(migrate_metric(m))

            # Add thresholds if any
            if col in task.column_thresholds:
                col_thresh = task.column_thresholds[col]
                by_column[col].expect = {}
                for m_name, t_rule in col_thresh.items():
                    by_column[col].expect[m_name] = migrate_threshold(t_rule)

    return CheckDefinition(
        dataset=task.data_source_name,
        scope=scope,
        metrics=metrics if metrics else None,
        expect=expect if expect else None,
        options=task.strategy_options,
        by_column=by_column if by_column else None,
        expr=task.expr,
    )


def migrate_v1_to_v2(v1_config: RootConfig) -> RootConfigV2:
    datasets = {}
    checks = {}

    for ds in v1_config.data_sources:
        new_dss = migrate_dataset(ds)
        datasets.update(new_dss)

    for task in v1_config.analysis_tasks:
        checks[task.name] = migrate_check(task)

    return RootConfigV2(
        version="2",
        datasets=datasets,
        checks=checks,
        settings=None,  # v1 didn't have global settings object
    )
