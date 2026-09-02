import re
from pathlib import Path
from typing import Any

# Re-implementing simplified models here to support contract mapping
# until contracts are fully updated to the main config model
from pydantic import BaseModel, Field

from heldtospec.config.models import (
    AnalysisTask,
    MetricSpec,
)
from heldtospec.config.models import (
    ParameterizedMetric as ParameterizedMetricV1,  # The import had alias V1?
    # Actually, mapper seems to use V1 and V2 to differentiate?
    # Let's import the current models and alias them to V2 if needed,
    # but the mapper logic seems to be creating V2 objects.
    # If V2 models are gone, we should use AnalysisTask/etc. but they structure might differ.
    # CheckDefinition(dataset, scope, metric, expect)
    # AnalysisTask(name, dataset, scope, checks=...)
)
from heldtospec.contracts.models import ContractDefinition
from heldtospec.log import logger


class Condition(BaseModel):
    min: float | None = None
    max: float | None = None
    eq: float | None = None


class ParameterizedMetric(BaseModel):
    name: str
    params: dict[str, Any] = Field(default_factory=dict)


class CheckDefinition(BaseModel):
    dataset: str
    scope: str
    metric: str | ParameterizedMetric
    expect: Condition | None = None
    #: The column this check belongs to, if any. It used to be passed to the
    #: metric as a `column` parameter, which no metric accepts - so the runner's
    #: "unexpected keyword argument" fallback re-ran the metric with *no*
    #: parameters at all, and the check was applied to every column in the
    #: dataset rather than the one the contract named.
    column: str | None = None


# ... old imports ...
from heldtospec.config import (
    DataSourceDefinition,
    FileSource,
    RootConfig,
    ThresholdRule,
)

# from heldtospec.config.models import MetricSpec as MetricSpecV1
# from heldtospec.config.models import ParameterizedMetric as ParameterizedMetricV1


def parse_duration(duration: str) -> float:
    """Parse duration string (e.g. '24h', '30m') to seconds."""
    match = re.match(r"^(\d+)([smhd])$", duration)
    if not match:
        # Try parsing as pure number (seconds)
        try:
            return float(duration)
        except ValueError as e:
            raise ValueError(f"Invalid duration format: {duration}") from e

    value = int(match.group(1))
    unit = match.group(2)

    if unit == "s":
        return float(value)
    elif unit == "m":
        return float(value * 60)
    elif unit == "h":
        return float(value * 3600)
    elif unit == "d":
        return float(value * 86400)
    return float(value)


def contract_to_checks(
    contract: ContractDefinition, dataset_name: str
) -> list[CheckDefinition]:
    """Translate enforceable schema, SLA, and expression promises into checks."""
    checks = []
    for col in contract.data_schema.columns:
        if not col.nullable:
            checks.append(
                CheckDefinition(
                    dataset=dataset_name,
                    scope="table",
                    metric=ParameterizedMetric(name="column_null_percentage"),
                    column=col.name,
                    expect=Condition(eq=0.0),
                )
            )
        if col.unique:
            checks.append(
                CheckDefinition(
                    dataset=dataset_name,
                    scope="table",
                    metric=ParameterizedMetric(name="column_uniqueness_percentage"),
                    column=col.name,
                    expect=Condition(eq=100.0),
                )
            )

        if col.allowed_values:
            checks.append(
                CheckDefinition(
                    dataset=dataset_name,
                    scope="table",
                    metric=ParameterizedMetric(
                        name="allowed_values",
                        params={"values": col.allowed_values},
                    ),
                    column=col.name,
                    expect=Condition(eq=0.0),
                )
            )

        if col.constraints:
            constraints = (
                col.constraints
                if isinstance(col.constraints, list)
                else [col.constraints]
            )
            for c in constraints:
                if c.min is not None or c.max is not None:
                    params: dict[str, Any] = {}
                    if c.min is not None:
                        params["min_value"] = c.min
                    if c.max is not None:
                        params["max_value"] = c.max

                    checks.append(
                        CheckDefinition(
                            dataset=dataset_name,
                            scope="table",
                            metric=ParameterizedMetric(
                                name="value_range", params=params
                            ),
                            column=col.name,
                            expect=Condition(eq=0.0),
                        )
                    )

                if c.regex:
                    checks.append(
                        CheckDefinition(
                            dataset=dataset_name,
                            scope="table",
                            metric=ParameterizedMetric(
                                name="regex_match", params={"pattern": c.regex}
                            ),
                            column=col.name,
                            expect=Condition(eq=100.0),
                        )
                    )

    if contract.data_schema.columns:
        checks.append(
            CheckDefinition(
                dataset=dataset_name,
                scope="table",
                metric=ParameterizedMetric(
                    name="schema_match",
                    params={
                        "expected_schema": {
                            col.name: col.type for col in contract.data_schema.columns
                        }
                    },
                ),
                expect=Condition(eq=1.0),
            )
        )

    if contract.sla:
        if contract.sla.freshness:
            max_age = parse_duration(contract.sla.freshness.max_age)
            checks.append(
                CheckDefinition(
                    dataset=dataset_name,
                    scope="table",
                    metric=ParameterizedMetric(
                        name="freshness_check",
                        params={
                            "timestamp_col": contract.sla.freshness.timestamp_column,
                            "max_age_seconds": max_age,
                        },
                    ),
                    expect=Condition(eq=100.0),  # freshness_check returns 100.0 on pass
                )
            )

        if contract.sla.completeness:
            if contract.sla.completeness.min_rows is not None:
                checks.append(
                    CheckDefinition(
                        dataset=dataset_name,
                        scope="table",
                        metric="row_count",
                        expect=Condition(min=float(contract.sla.completeness.min_rows)),
                    )
                )

            max_null = contract.sla.completeness.max_null_percentage
            if max_null is not None:
                limit = float(max_null) * 100.0
                for col in contract.data_schema.columns:
                    checks.append(
                        CheckDefinition(
                            dataset=dataset_name,
                            scope="table",
                            metric=ParameterizedMetric(name="column_null_percentage"),
                            column=col.name,
                            expect=Condition(max=limit),
                        )
                    )

        if contract.sla.quality and contract.sla.quality.min_validity is not None:
            logger.warning(
                "Contract '%s' declares sla.quality.min_validity=%s, which is "
                "NOT enforced - heldtospec has no validity metric to check it "
                "against. Express the guarantee as column constraints or an "
                "explicit check instead.",
                contract.name,
                contract.sla.quality.min_validity,
            )

    for check in contract.checks:
        if check.expr:
            checks.append(
                CheckDefinition(
                    dataset=dataset_name,
                    scope="table",
                    metric=ParameterizedMetric(
                        name="expr_check", params={"expression": check.expr}
                    ),
                    expect=Condition(eq=100.0),
                )
            )
        elif check.metric:
            logger.warning(
                "Contract '%s' check '%s' names metric '%s' with no expected "
                "value, so it cannot fail. Use `expr` for a condition, or a "
                "column constraint.",
                contract.name,
                check.name,
                check.metric,
            )
        else:
            logger.warning(
                "Contract '%s' check '%s' has neither `expr` nor `metric` and "
                "does nothing.",
                contract.name,
                check.name,
            )

    return checks


def checks_to_v1_config(checks: list[CheckDefinition], data_path: Path) -> RootConfig:
    """
    Convert a list of v2 CheckDefinitions to a v1 RootConfig for execution.
    """
    if not checks:
        return RootConfig()

    dataset_name = checks[0].dataset

    ds = DataSourceDefinition(
        name=dataset_name, files=[FileSource(path=str(data_path), alias=dataset_name)]
    )

    tasks: list[AnalysisTask] = []
    for i, check in enumerate(checks):
        # Convert metric
        metrics_v1: list[MetricSpec] = []

        def convert_metric(
            m: str | ParameterizedMetric,
        ) -> MetricSpec:
            if isinstance(m, str):
                return m
            return ParameterizedMetricV1(name=m.name, parameters=m.params)

        # CheckDefinition.metric is a single required field. An earlier plural
        # `check.metrics` branch lived here and raised AttributeError on every
        # call, because no such field has ever existed on the model.
        if check.metric:
            metrics_v1.append(convert_metric(check.metric))

        # Convert expectations to thresholds
        thresholds: dict[str, ThresholdRule] = {}
        if check.expect:
            # CheckDefinition has one metric and one condition, so the target
            # metric name is unambiguous after conversion.
            first = metrics_v1[0]
            m_name = first if isinstance(first, str) else first.name
            thresholds[m_name] = ThresholdRule(
                min=check.expect.min,
                max=check.expect.max,
                eq=check.expect.eq,
            )

        # Determine scope.
        #
        # A check naming a column has to be *scoped* to it. Emitting the metric
        # as a task-level `default_metrics` entry ran it against every column in
        # the dataset, so a contract declaring one key column unique failed on
        # the columns it had said nothing about:
        #
        #   Threshold violation: column_uniqueness_percentage on other:
        #     33.33333333333333 eq 100.0
        #
        # `columns: {name: [metric]}` under `each_column` applies it to exactly
        # the column the contract named.
        # A check with no column is table-level. It used to fall back to
        # `column_global`, which iterates every column, so a table-level
        # expression was evaluated once per column and died on the slices that
        # did not contain the columns it names:
        #
        #   Error in expr_check: unable to find column "amount";
        #     valid columns: ["label"]        -> exit 6
        view = "table"
        if check.scope == "each_row":
            view = "each_row"
        elif check.column:
            view = "each_column"

        # `metrics=` is not a field on AnalysisTask (the field is
        # `default_metrics`, aliased `checks`). Pydantic silently discarded it,
        # so every contract-derived task was built with NO metrics at all -
        # `heldtospec contract verify` ran, reported success, and checked nothing.
        if check.column:
            task = AnalysisTask(
                name=f"contract_check_{i}",
                data_source_name=check.dataset,
                scope=view,
                thresholds=thresholds,
                columns={check.column: metrics_v1},
            )
        else:
            task = AnalysisTask(
                name=f"contract_check_{i}",
                data_source_name=check.dataset,
                scope=view,
                thresholds=thresholds,
                default_metrics=metrics_v1,
            )
        tasks.append(task)

    return RootConfig(data_sources=[ds], analysis_tasks=tasks)
