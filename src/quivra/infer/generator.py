from datetime import datetime
from typing import Any

import polars as pl

from .strategy import InferenceStrategy
from .types import ColumnProfile, InferredSchema


def _normalise_check(check: Any) -> Any:
    """Render a check in the form the config schema actually accepts.

    The builders here write `{"range_check": {"min": 0}}`, which reads well but
    is not the config language: `ParameterizedMetric` requires
    `{"name": ..., "parameters": {...}}`, which is what every example config
    and the docs use. Emitting the shorthand produced configs quivra refused
    to load:

        validate.0.checks.0.ParameterizedMetric.name: Field required
        validate.0.checks.0.ParameterizedMetric.schema_match: unknown option

    Normalising here rather than at each call site means a new check cannot
    reintroduce the shorthand by being written the same way as its neighbours.
    """
    if isinstance(check, str):
        return check
    if isinstance(check, dict):
        if "name" in check:
            return check  # already the documented form
        if len(check) == 1:
            [(metric_name, params)] = check.items()
            if isinstance(params, dict):
                return {"name": metric_name, "parameters": params}
    return check


def generate_config(
    schema: InferredSchema, source_name: str = "main", strictness: str = "moderate"
) -> dict[str, Any]:
    """
    Generates a Quivra Config (V2) dictionary from an inferred schema.
    """

    # 1. Determine thresholds from strictness
    # strict: 0 tolerance.
    # moderate: 1% null tolerance, 10% range buffer.
    # relaxed: 5% null tolerance, 20% range buffer.

    if strictness == "strict":
        null_tolerance = 0.0
        range_buffer = 0.0
    elif strictness == "relaxed":
        null_tolerance = 0.05
        range_buffer = 0.20
    else:  # moderate
        null_tolerance = 0.01
        range_buffer = 0.10

    checks: list[dict[str, Any]] = []

    # Helper to add a check task
    def add_task(
        name: str,
        scope: str,
        check_list: list[str | dict[str, Any]],
        columns: list[str] | None = None,
        thresholds: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        normalised = [_normalise_check(c) for c in check_list]
        task: dict[str, Any] = {
            "name": name,
            "dataset": source_name,
            "scope": scope,
        }
        if thresholds:
            task["thresholds"] = thresholds
        if columns:
            # "run these checks against these columns" is spelled
            # `column_metrics: [{cols: [...], metrics: [...]}]`. This used to
            # set `columns: [...]` alongside `checks`, but AnalysisTask.columns
            # is a dict[str, list[...]] mapping, so a list of names failed:
            #     validate.1.columns: Input should be a valid dictionary
            task["column_metrics"] = [{"cols": columns, "metrics": normalised}]
        else:
            task["checks"] = normalised
        checks.append(task)

    # 2. Schema Match (Table Level)
    # We can define expected schema.
    # check: schema_match
    # The generic inference type is useful for choosing rules, but not exact
    # enough for schema verification: UInt8, UInt64 and Int32 all map to
    # ``integer`` (which schema_match normalizes to Int64). The generated
    # config consequently failed on the very Parquet file it was inferred
    # from. Preserve the source Polars dtype for this exact check.
    column_types = {c.name: c.source_dtype or c.inferred_type for c in schema.columns}
    add_task(
        "inferred_schema_check",
        "table",
        # `expected_schema`, not `columns`: SchemaMatch.__call__ takes
        # expected_schema, so the generated config loaded and then died with
        # "SchemaMatch.__call__() got an unexpected keyword argument 'columns'".
        [{"schema_match": {"expected_schema": column_types}}],
    )

    # 3. Completeness (Column Level)
    # Group columns by nullable status
    not_null_cols = []

    for col in schema.columns:
        # If strict/moderate, we might want to enforce not-null if observed nulls < tolerance
        # Actually, if nullable is True in profile, it means we SAW nulls (or relaxed mode assumed them).
        # But if we saw 0 nulls, we should enforce 0 nulls (unless relaxed).

        # If observed nulls <= tolerance, we can enforce a limit.
        if col.null_percentage <= null_tolerance:
            # But if it's 0, we can enforce 0.
            # If it's 0.005, and tolerance is 0.01, we can enforce max: 0.01 ??
            # Usually users want to know if it stays low.

            # Simplified logic:
            # If observed 0 nulls -> enforce max: 0 (or tolerance if not strict)

            if col.null_percentage == 0.0 and not col.nullable:
                not_null_cols.append(col.name)

    if not_null_cols:
        # We can add a single task for all not-null columns
        # Note: tolerance is fraction (0.01), metric is percentage (0-100)
        max_val = (0.0 if strictness == "strict" else null_tolerance) * 100.0
        # `max` is a *threshold*, not a parameter. Emitting it as a parameter
        # produced a config quivra's own validator rejected:
        #
        #   Metric 'column_null_percentage' does not accept parameters,
        #     but got: ['max']
        #
        # and which would now fail at run time too, since execute_metric
        # rejects parameters a metric cannot accept.
        add_task(
            "check_completeness",
            "each_column",
            ["column_null_percentage"],
            columns=not_null_cols,
            thresholds={"column_null_percentage": {"max": max_val}},
        )

    # 4. Uniqueness (Table Level - for PK candidates)
    for col in schema.columns:
        if col.unique_percentage > 0.99:  # Candidate for unique key
            # Enforce 100% if currently 100%
            threshold = 1.0 if col.unique_percentage == 1.0 else col.unique_percentage
            if strictness != "strict" and threshold == 1.0:
                threshold = (
                    0.99  # Allow slight dups in moderate/relaxed? Maybe not for IDs.
                )

            # If it's an ID column, usually we want 1.0.
            # Let's stick to observed.

            # Neither `column` nor `min` is a parameter of this metric: the
            # column is chosen by scoping the task to it, and `min` is a
            # threshold.
            add_task(
                f"{col.name}_uniqueness",
                "each_column",
                ["column_uniqueness_percentage"],
                columns=[col.name],
                thresholds={"column_uniqueness_percentage": {"min": threshold * 100.0}},
            )

    # 5. Ranges (Numeric)
    for col in schema.columns:
        if col.inferred_type in ("integer", "float"):
            if col.min_value is not None and col.max_value is not None:
                # Calculate buffer
                val_range = col.max_value - col.min_value
                if val_range == 0:
                    val_range = abs(col.min_value) * 0.1 if col.min_value != 0 else 1.0

                buffer = val_range * range_buffer

                lower = col.min_value - buffer
                upper = col.max_value + buffer

                # Integers shouldn't have float bounds if strict?
                if col.inferred_type == "integer":
                    lower = int(lower)
                    upper = int(upper)

                # `min`/`max` really are `range_check`'s own parameters, but
                # `column` is not, so the task is scoped to the column instead.
                #
                # The threshold is `eq: 100`, not `eq: 0`. quivra ships two
                # range metrics with opposite return semantics and different
                # parameter names:
                #
                #   range_check(min, max)          -> % of values WITHIN range
                #   value_range(min_value, max_value) -> COUNT of values OUTSIDE
                #
                # I wrote `eq: 0` here first, by analogy with `value_range`,
                # and the generated config then failed against the very data it
                # was inferred from:
                #
                #   Threshold violation: range_check on id: 100.0 eq 0.0
                add_task(
                    f"{col.name}_range",
                    "each_column",
                    [{"range_check": {"min": lower, "max": upper}}],
                    columns=[col.name],
                    thresholds={"range_check": {"eq": 100}},
                )

    # 5a. String lengths.
    #
    # `min_length`/`max_length` were inferred, stored on the profile and read
    # by no generator - while `string_length_range(min_length, max_length)`
    # exists and is exactly the rule they describe. It returns the COUNT of
    # strings outside the range, so the threshold is `eq: 0` (unlike
    # `regex_match` just below, which returns a percentage - the two read
    # alike and behave oppositely).
    for col in schema.columns:
        if col.inferred_type == "string" and col.min_length is not None:
            lower = col.min_length
            upper = col.max_length
            if range_buffer and upper is not None:
                upper = int(upper * (1 + range_buffer)) or upper
                lower = max(0, int(lower * (1 - range_buffer)))
            add_task(
                f"{col.name}_length",
                "each_column",
                [
                    {
                        "string_length_range": {
                            "min_length": lower,
                            "max_length": upper,
                        }
                    }
                ],
                columns=[col.name],
                thresholds={"string_length_range": {"eq": 0}},
            )

    # 5b. Detected patterns.
    #
    # `detect_common_pattern` identifies emails, UUIDs, ISO dates and the like,
    # `engine.py` stores the regex on the profile - and nothing read it:
    #
    #   $ grep -rn "pattern_regex" src/quivra/
    #     infer/engine.py:94:  pattern_regex=pattern,
    #     infer/types.py:20:   pattern_regex: str | None = None
    #
    # So `quivra infer` recognised that a column holds email addresses and then
    # generated a config that did not check it. `regex_match` returns the
    # percentage of values matching, hence `eq: 100`.
    for col in schema.columns:
        if col.pattern_regex:
            add_task(
                f"{col.name}_pattern",
                "each_column",
                [{"regex_match": {"pattern": col.pattern_regex}}],
                columns=[col.name],
                thresholds={"regex_match": {"eq": 100}},
            )

    # 6. Categorical / Allowed Values
    for col in schema.columns:
        if col.allowed_values and len(col.allowed_values) > 0:
            # `values` is the real parameter; `column` is not one.
            add_task(
                f"{col.name}_allowed_values",
                "each_column",
                [{"allowed_values": {"values": col.allowed_values}}],
                columns=[col.name],
                thresholds={"allowed_values": {"eq": 0}},
            )

    config = {
        "version": "0.2",
        "sources": [
            {
                "name": source_name,
                "files": [
                    {"alias": source_name, "path": "TODO_REPLACE_WITH_ACTUAL_PATH"}
                ],
            }
        ],
        "validate": checks,
    }

    return config
