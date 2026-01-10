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

    def make_metric(name: str, **params) -> dict[str, Any]:
        return {"name": name, "parameters": params}

    # Helper to add a check task
    def add_task(
        name: str,
        scope: str,
        check_list: list[dict[str, Any]],
        column_metrics: dict[str, list[dict[str, Any]]] | None = None,
    ):
        task = {
            "name": name,
            "dataset": source_name,
            "scope": scope,
            "checks": check_list,
        }
        if column_metrics:
            task["columns"] = column_metrics
        checks.append(task)

    # 2. Schema Match (Table Level)
    column_types = {c.name: c.inferred_type for c in schema.columns}
    add_task(
        "inferred_schema_check",
        "table",
        [make_metric("schema_match", expected_schema=column_types)], 
    )

    # 3. Completeness (Column Level)
    not_null_cols = []
    for col in schema.columns:
        if col.null_percentage <= null_tolerance:
            if col.null_percentage == 0.0 and not col.nullable:
                not_null_cols.append(col.name)

    if not_null_cols:
        col_map = {}
        metric = make_metric("column_null_percentage")
        for c in not_null_cols:
            col_map[c] = [metric]

        add_task(
            "check_completeness",
            "each_column",
            [], 
            column_metrics=col_map,
        )

    # 4. Uniqueness (Table Level - for PK candidates metric)
    for col in schema.columns:
        if col.unique_percentage > 0.99:
            add_task(
                f"{col.name}_uniqueness",
                "each_column", 
                [],
                column_metrics={col.name: [make_metric("column_uniqueness_percentage")]}
            )

    # 5. Ranges (Numeric)
    for col in schema.columns:
        if col.inferred_type in ("integer", "float"):
            if col.min_value is not None and col.max_value is not None:
                val_range = col.max_value - col.min_value
                if val_range == 0:
                    val_range = abs(col.min_value) * 0.1 if col.min_value != 0 else 1.0

                buffer = val_range * range_buffer
                lower = col.min_value - buffer
                upper = col.max_value + buffer

                if col.inferred_type == "integer":
                    lower = int(lower)
                    upper = int(upper)

                add_task(
                    f"{col.name}_range",
                    "each_column",
                    [],
                    column_metrics={col.name: [make_metric("range_check", min=lower, max=upper)]}
                )

    # 6. Categorical / Allowed Values
    for col in schema.columns:
        if col.allowed_values and len(col.allowed_values) > 0:
            add_task(
                f"{col.name}_allowed_values",
                "each_column",
                [],
                column_metrics={col.name: [make_metric("allowed_values", values=col.allowed_values)]}
            )

    # Correct structure for sources as list
    config = {
        "version": "0.2",
        "sources": [
            {
                "name": source_name,
                "files": [
                    {
                        "alias": "main",
                        "path": "TODO_REPLACE_WITH_ACTUAL_PATH"
                    }
                ]
            }
        ],
        "validate": checks,
    }

    return config
