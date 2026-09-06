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
    #: The clause paths this check discharges, recorded at the point of
    #: emission rather than recovered afterwards by matching column and metric
    #: names. Name-matching a check back to the promise it answers over-counts
    #: -- one `schema_match` looks like it answers every column's type promise
    #: because it mentions all of them, and a `column_null_percentage` emitted
    #: for a table-level null SLA looks like the column's own `not_null`. A
    #: link written where the check is built cannot make either mistake.
    clauses: list[str] = Field(default_factory=list)
    #: For a foreign-key check: the alias the parent table is bound to, and the
    #: file it is read from. Carried on the check rather than resolved later
    #: because `checks_to_v1_config` has to declare the parent as a data source
    #: *and* bind it into the task's `references:` block, and both need the same
    #: pair.
    reference_alias: str | None = None
    reference_path: str | None = None


class ClauseFinding(BaseModel):
    """A promise the compiler read and could not turn into an artifact."""

    clause: str
    kind: str
    message: str


class CompilationResult(BaseModel):
    """What the contract promised, and what of it became a check.

    Returned instead of a bare check list so that "nothing was compiled for
    this clause" has somewhere to go. The list on its own could only report
    what succeeded, which is why a declared foreign key could be rendered into
    published documentation as a guarantee and reach the runner as nothing at
    all.
    """

    checks: list[CheckDefinition] = Field(default_factory=list)
    findings: list[ClauseFinding] = Field(default_factory=list)

    @property
    def discharged(self) -> set[str]:
        """Clause paths that at least one compiled check answers."""
        return {clause for check in self.checks for clause in check.clauses}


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


def _column_checks(
    col: Any,
    dataset_name: str,
    reference_paths: dict[str, str],
) -> list[CheckDefinition]:
    """Every check one column's promises compile to.

    Split out of `contract_to_checks` so the function that walks a contract
    stays readable at a glance. The emission sites keep their clause tags:
    those are the link a verdict is later attributed by, and a tag written
    anywhere but where the check is built is a tag that can drift from it.
    """
    checks: list[CheckDefinition] = []
    if not col.nullable:
        checks.append(
            CheckDefinition(
                dataset=dataset_name,
                scope="table",
                metric=ParameterizedMetric(name="column_null_percentage"),
                column=col.name,
                expect=Condition(eq=0.0),
                clauses=[f"{col.name}/not_null"],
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
                clauses=[f"{col.name}/unique"],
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
                clauses=[f"{col.name}/allowed_values"],
            )
        )

    # A foreign key is enforceable -- `metrics/cross_table/integrity.py`
    # has answered exactly this question since before contracts existed --
    # but only against the table it points at. `docs_generator` renders the
    # clause to consumers as "Foreign Key: References orders.customer_id",
    # so a contract could publish the guarantee, lint clean, verify clean,
    # and be protected by nothing at all. It compiles now when the parent
    # is supplied, and is reported as a finding when it is not.
    if col.references:
        parent_alias, _, parent_column = col.references.partition(".")
        parent_path = reference_paths.get(parent_alias)
        if parent_path and parent_column:
            checks.append(
                CheckDefinition(
                    dataset=dataset_name,
                    scope="table",
                    metric=ParameterizedMetric(
                        name="referential_integrity",
                        params={
                            "column": col.name,
                            "parent": parent_alias,
                            "parent_column": parent_column,
                        },
                    ),
                    # `referential_integrity` returns the ratio of child
                    # rows whose key exists in the parent, so perfect
                    # integrity is 1.0 and the rule that fits is a floor.
                    expect=Condition(min=1.0),
                    clauses=[f"{col.name}/references"],
                    reference_alias=parent_alias,
                    reference_path=parent_path,
                )
            )

    if col.constraints:
        constraints = (
            col.constraints if isinstance(col.constraints, list) else [col.constraints]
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
                        metric=ParameterizedMetric(name="value_range", params=params),
                        column=col.name,
                        expect=Condition(eq=0.0),
                        clauses=[
                            f"{col.name}/range_{edge}"
                            for edge, bound in (("min", c.min), ("max", c.max))
                            if bound is not None
                        ],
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
                        clauses=[f"{col.name}/regex"],
                    )
                )
    return checks


def contract_to_checks(
    contract: ContractDefinition,
    dataset_name: str,
    reference_paths: dict[str, str] | None = None,
) -> list[CheckDefinition]:
    """Translate enforceable schema, SLA, and expression promises into checks.

    `reference_paths` maps a parent table alias to a file the parent data can
    be read from. A foreign key can only be checked against the table it points
    at, so without one the clause compiles to nothing -- which
    `compile_contract` reports as a finding rather than leaving silent.
    """
    reference_paths = reference_paths or {}
    checks = []
    for col in contract.data_schema.columns:
        checks.extend(_column_checks(col, dataset_name, reference_paths))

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
                clauses=[f"{col.name}/type" for col in contract.data_schema.columns],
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
                    clauses=["<table>/freshness"],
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
                        clauses=["<table>/min_rows"],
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
                            clauses=["<table>/max_null_percentage"],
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
                    clauses=["<table>/expr"],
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

    # A foreign-key check reads two tables. The parent is declared as its own
    # data source and bound into the task's `references:` block below; the
    # evaluator injects it as the `references` dict the metric expects.
    parent_sources: dict[str, DataSourceDefinition] = {}
    for check in checks:
        if check.reference_alias and check.reference_path:
            parent_sources.setdefault(
                check.reference_alias,
                DataSourceDefinition(
                    name=check.reference_alias,
                    files=[
                        FileSource(
                            path=check.reference_path, alias=check.reference_alias
                        )
                    ],
                ),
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
        # A foreign-key metric takes the child column as a *parameter* and
        # reads the whole slice, so it must not also be scoped per-column: the
        # `each_column` view would hand it one column at a time and the
        # parameter would name a column the slice does not contain.
        references = (
            {check.reference_alias: check.reference_alias}
            if check.reference_alias
            else {}
        )
        if references:
            view = "table"

        if check.column and not references:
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
                references=references,
            )
        tasks.append(task)

    return RootConfig(data_sources=[ds, *parent_sources.values()], analysis_tasks=tasks)


#: What to tell someone about a promise that compiled to nothing. Keyed by
#: clause kind, because "no check was built" is the same fact with a different
#: remedy each time -- and a finding that does not say what to do about it gets
#: read once and then filtered.
_UNDEFENDED_MESSAGE: dict[str, str] = {
    "references": (
        "declares a foreign key, but no parent table was supplied. Pass "
        "--reference <alias>=<path> so the key can be checked against it, or "
        "record `accepted: {references: <reason>}` on the column."
    ),
    "min_validity": (
        "declares sla.quality.min_validity, which no metric implements. "
        "Express the guarantee as column constraints or an explicit check, or "
        "record `accepted: {min_validity: <reason>}` on the sla."
    ),
    "inert_check": (
        "names a check with no condition to test, so it cannot fail. Give it "
        "an `expr`, or record `accepted: <reason>` on the check."
    ),
    "expr": ("declares an expression check that produced no compiled metric."),
}

_DEFAULT_UNDEFENDED_MESSAGE = (
    "is declared in the contract but compiles to no check, so nothing enforces "
    "it. Wire it, or record why it is deliberately undefended under `accepted`."
)


def compile_contract(
    contract: ContractDefinition,
    dataset_name: str,
    reference_paths: dict[str, str] | None = None,
) -> CompilationResult:
    """Compile a contract, and report every promise that did not become a check.

    The findings are produced by reconciling two things built independently:
    the clause register read straight off the contract, and the clause tags the
    compiler wrote as it emitted each check. Neither is derived from the other,
    so a promise the compiler forgets cannot hide -- the register still lists
    it, and nothing claims to discharge it.

    That independence is also what makes the reverse direction meaningful. A
    check tagged with a clause the register does not contain means the two have
    drifted apart, and is reported rather than ignored: the alternative is a
    compiler quietly discharging promises the contract never made.
    """
    from heldtospec.contracts.clauses import enumerate_clauses

    clauses = enumerate_clauses(contract)
    checks = contract_to_checks(contract, dataset_name, reference_paths)

    discharged = {clause for check in checks for clause in check.clauses}
    known = {clause.path for clause in clauses}
    findings: list[ClauseFinding] = []

    for clause in clauses:
        if clause.path in discharged or clause.accepted:
            continue
        findings.append(
            ClauseFinding(
                clause=clause.path,
                kind="undefended",
                message=f"{clause.path} "
                + _UNDEFENDED_MESSAGE.get(
                    clause.kind.value, _DEFAULT_UNDEFENDED_MESSAGE
                ),
            )
        )

    for orphan in sorted(discharged - known):
        findings.append(
            ClauseFinding(
                clause=orphan,
                kind="drift",
                message=(
                    f"a compiled check claims to discharge {orphan}, which the "
                    "contract does not promise. The compiler and the clause "
                    "register disagree; one of them is wrong."
                ),
            )
        )

    return CompilationResult(checks=checks, findings=findings)
