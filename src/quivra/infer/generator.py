from datetime import datetime
from typing import Any, Dict, List, Optional

import polars as pl

from .strategy import InferenceStrategy
from .types import ColumnProfile, InferredSchema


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

    checks = []

    # Helper to add a check task
    def add_task(
        name: str,
        scope: str,
        check_list: list[dict[str, Any]],
        columns: list[str] | None = None,
    ):
        task = {
            "name": name,
            "dataset": source_name,
            "scope": scope,
            "checks": check_list,
        }
        if columns:
            task["columns"] = columns
        checks.append(task)

    def make_metric(name: str, **params) -> dict[str, Any]:
        return {"name": name, "parameters": params}

    # 2. Schema Match (Table Level)
    # We can define expected schema.
    # check: schema_match
    column_types = {c.name: c.inferred_type for c in schema.columns}
    add_task(
        "inferred_schema_check",
        "table",
        [make_metric("schema_match", columns=column_types)],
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
        add_task(
            "check_completeness",
            "each_column",
            [
                make_metric(
                    "column_null_percentage",
                    max=0.0 if strictness == "strict" else null_tolerance,
                )
            ],
            columns=not_null_cols,
        )

    # 4. Uniqueness (Table Level - for PK candidates)
    for col in schema.columns:
        if col.unique_percentage > 0.99:  # Candidate for unique key
            # Enforce 100% if currently 100%
            threshold = 1.0 if col.unique_percentage == 1.0 else col.unique_percentage
            if not (strictness == "strict") and threshold == 1.0:
                threshold = (
                    0.99  # Allow slight dups in moderate/relaxed? Maybe not for IDs.
                )

            # If it's an ID column, usually we want 1.0.
            # Let's stick to observed.

            add_task(
                f"{col.name}_uniqueness",
                "table",
                [
                    make_metric(
                        "column_uniqueness_percentage", column=col.name, min=threshold
                    )
                ],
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

                add_task(
                    f"{col.name}_range",
                    "table",  # Using table scope to target specific column with params easily
                    [
                        make_metric(
                            "range_check", column=col.name, min=lower, max=upper
                        )
                    ],
                )

    # 6. Categorical / Allowed Values
    for col in schema.columns:
        if col.allowed_values and len(col.allowed_values) > 0:
            add_task(
                f"{col.name}_allowed_values",
                "table",
                [
                    make_metric(
                        "allowed_values", column=col.name, values=col.allowed_values
                    )
                ],
            )

    config = {
        "version": "0.2",
        "sources": {
            source_name: {
                "path": "TODO_REPLACE_WITH_ACTUAL_PATH"
                # The generator doesn't know the path unless passed, or we fill it in the CLI
            }
        },
        "validate": checks,
    }

    return config
