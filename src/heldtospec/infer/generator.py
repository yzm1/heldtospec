from typing import Any

from .types import ColumnProfile, InferredSchema

Check = str | dict[str, Any]
Task = dict[str, Any]


def _normalise_check(check: Any) -> Any:
    """Render a check in the parameterized form accepted by the config schema."""
    if isinstance(check, str):
        return check
    if isinstance(check, dict):
        if "name" in check:
            return check
        if len(check) == 1:
            [(metric_name, params)] = check.items()
            if isinstance(params, dict):
                return {"name": metric_name, "parameters": params}
    return check


def _strictness_limits(strictness: str) -> tuple[float, float]:
    """Return null tolerance and range buffer for an inference profile."""
    if strictness == "strict":
        return 0.0, 0.0
    if strictness == "relaxed":
        return 0.05, 0.20
    return 0.01, 0.10


def _append_task(
    tasks: list[Task],
    *,
    name: str,
    source_name: str,
    scope: str,
    checks: list[Check],
    columns: list[str] | None = None,
    thresholds: dict[str, dict[str, Any]] | None = None,
) -> None:
    """Append one schema-valid analysis task."""
    normalised = [_normalise_check(check) for check in checks]
    task: Task = {"name": name, "dataset": source_name, "scope": scope}
    if thresholds:
        task["thresholds"] = thresholds
    if columns:
        task["column_metrics"] = [{"cols": columns, "metrics": normalised}]
    else:
        task["checks"] = normalised
    tasks.append(task)


def _add_schema_task(
    tasks: list[Task], schema: InferredSchema, source_name: str
) -> None:
    # Generic inferred types are not precise enough for schema verification;
    # preserve the source Polars dtype whenever inference captured it.
    expected = {
        column.name: column.source_dtype or column.inferred_type
        for column in schema.columns
    }
    _append_task(
        tasks,
        name="inferred_schema_check",
        source_name=source_name,
        scope="table",
        checks=[{"schema_match": {"expected_schema": expected}}],
        # Without this the schema check computes a verdict that nothing acts on.
        # `schema_match` returns 1.0 when every expected column is present with
        # a matching type and 0.0 otherwise, so `min: 1.0` is the rule its own
        # docstring prescribes. Emitted untresholded, a config produced by
        # `heldtospec infer` scored 0.0 against data whose columns had all become
        # strings - a total schema mismatch, correctly detected - and still
        # exited 0.
        thresholds={"schema_match": {"min": 1.0}},
    )


def _add_completeness_task(
    tasks: list[Task],
    columns: list[ColumnProfile],
    source_name: str,
    strictness: str,
    null_tolerance: float,
) -> None:
    not_null = [
        column.name
        for column in columns
        if column.null_percentage <= null_tolerance
        and column.null_percentage == 0.0
        and not column.nullable
    ]
    if not not_null:
        return
    maximum = (0.0 if strictness == "strict" else null_tolerance) * 100.0
    _append_task(
        tasks,
        name="check_completeness",
        source_name=source_name,
        scope="each_column",
        checks=["column_null_percentage"],
        columns=not_null,
        thresholds={"column_null_percentage": {"max": maximum}},
    )


def _add_uniqueness_tasks(
    tasks: list[Task],
    columns: list[ColumnProfile],
    source_name: str,
    strictness: str,
) -> None:
    for column in columns:
        if column.unique_percentage <= 0.99:
            continue
        minimum = 1.0 if column.unique_percentage == 1.0 else column.unique_percentage
        if strictness != "strict" and minimum == 1.0:
            minimum = 0.99
        _append_task(
            tasks,
            name=f"{column.name}_uniqueness",
            source_name=source_name,
            scope="each_column",
            checks=["column_uniqueness_percentage"],
            columns=[column.name],
            thresholds={"column_uniqueness_percentage": {"min": minimum * 100.0}},
        )


def _numeric_bounds(
    column: ColumnProfile, range_buffer: float
) -> tuple[int | float, int | float]:
    assert column.min_value is not None and column.max_value is not None
    value_range = column.max_value - column.min_value
    if value_range == 0:
        value_range = abs(column.min_value) * 0.1 if column.min_value != 0 else 1.0
    buffer = value_range * range_buffer
    lower = column.min_value - buffer
    upper = column.max_value + buffer
    if column.inferred_type == "integer":
        return int(lower), int(upper)
    return lower, upper


def _add_range_tasks(
    tasks: list[Task],
    columns: list[ColumnProfile],
    source_name: str,
    range_buffer: float,
) -> None:
    for column in columns:
        if column.inferred_type not in ("integer", "float"):
            continue
        if column.min_value is None or column.max_value is None:
            continue
        lower, upper = _numeric_bounds(column, range_buffer)
        _append_task(
            tasks,
            name=f"{column.name}_range",
            source_name=source_name,
            scope="each_column",
            checks=[{"range_check": {"min": lower, "max": upper}}],
            columns=[column.name],
            thresholds={"range_check": {"eq": 100}},
        )


def _add_string_length_tasks(
    tasks: list[Task],
    columns: list[ColumnProfile],
    source_name: str,
    range_buffer: float,
) -> None:
    for column in columns:
        if column.inferred_type != "string" or column.min_length is None:
            continue
        lower = column.min_length
        upper = column.max_length
        if range_buffer and upper is not None:
            upper = int(upper * (1 + range_buffer)) or upper
            lower = max(0, int(lower * (1 - range_buffer)))
        _append_task(
            tasks,
            name=f"{column.name}_length",
            source_name=source_name,
            scope="each_column",
            checks=[
                {
                    "string_length_range": {
                        "min_length": lower,
                        "max_length": upper,
                    }
                }
            ],
            columns=[column.name],
            thresholds={"string_length_range": {"eq": 0}},
        )


def _add_pattern_tasks(
    tasks: list[Task], columns: list[ColumnProfile], source_name: str
) -> None:
    for column in columns:
        if not column.pattern_regex:
            continue
        _append_task(
            tasks,
            name=f"{column.name}_pattern",
            source_name=source_name,
            scope="each_column",
            checks=[{"regex_match": {"pattern": column.pattern_regex}}],
            columns=[column.name],
            thresholds={"regex_match": {"eq": 100}},
        )


def _add_allowed_value_tasks(
    tasks: list[Task], columns: list[ColumnProfile], source_name: str
) -> None:
    for column in columns:
        if not column.allowed_values:
            continue
        _append_task(
            tasks,
            name=f"{column.name}_allowed_values",
            source_name=source_name,
            scope="each_column",
            checks=[{"allowed_values": {"values": column.allowed_values}}],
            columns=[column.name],
            thresholds={"allowed_values": {"eq": 0}},
        )


def generate_config(
    schema: InferredSchema, source_name: str = "main", strictness: str = "moderate"
) -> dict[str, Any]:
    """Generate a HeldToSpec configuration from an inferred schema."""
    null_tolerance, range_buffer = _strictness_limits(strictness)
    tasks: list[Task] = []
    _add_schema_task(tasks, schema, source_name)
    _add_completeness_task(
        tasks, schema.columns, source_name, strictness, null_tolerance
    )
    _add_uniqueness_tasks(tasks, schema.columns, source_name, strictness)
    _add_range_tasks(tasks, schema.columns, source_name, range_buffer)
    _add_string_length_tasks(tasks, schema.columns, source_name, range_buffer)
    _add_pattern_tasks(tasks, schema.columns, source_name)
    _add_allowed_value_tasks(tasks, schema.columns, source_name)
    return {
        "version": "0.2",
        "sources": [
            {
                "name": source_name,
                "files": [
                    {"alias": source_name, "path": "TODO_REPLACE_WITH_ACTUAL_PATH"}
                ],
            }
        ],
        "validate": tasks,
    }
