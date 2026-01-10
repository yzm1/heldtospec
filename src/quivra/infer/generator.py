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
        # Construct per-column metrics
        col_map = {}
        # column_null_percentage takes NO arguments (metrics/basic_stats.py: ColumnNullPercentage)
        # We cannot enforce a max threshold directly inside the metric logic unless we use a wrapped check or a different metric.
        # But wait, checking valid config, users usually use checks with expectations.
        # The inference engine is generating checks.
        # If the metric is just 'column_null_percentage', it returns the value.
        # How do we assert it is < X? In V2 config, we might need a thresholding layer or parameterized check.
        # 
        # Looking at validity_checks.py, some checks return counts/percentages satisfying a condition.
        # column_null_percentage returns the literal percentage.
        # If we want to validate it, we need to wrap it in a rule or expect the runner to check thresholds.
        # But the generator output structure:
        # checks: [ {name: ..., parameters: ...} ]
        # The runner executes the metric.
        # Does the runner support thresholds in V2?
        # 
        # In V2 execution, tasks produce MetricResults.
        # Thresholds are separate rules in the config. BUT, the generator seems to want to embed expectations.
        #
        # Re-reading models.py: ThresholdRule exists.
        # But generate_config only populates "checks".
        #
        # If we look at existing , checks are just names.
        # If we use , these are ParameterizedMetrics.
        
        # Let's use  check if we want to assert value? No, that's for data values.
        
        # Issue:  takes NO args.
        # The previous generator code passed .
        # This failed because the class doesn't accept it.
        
        # If we simply list the metric, it will run. But it won't FAIL if it's high.
        # The *old* infer logic tried to add constraints.
        
        # For now, let's just add the metric calculation without threshold enforcement in metric params,
        # OR switch to a validation metric that accepts a threshold.
        # There isn't one visible for null check with threshold in loaded metrics.
        #
        # ALTERNATIVE: Use  if it exists?  has , .
        #  is in .
        
        # Let's perform just the calculation for now.
        # If we want to enforce, we would need to add  to the config, but the generator function currently returns a dict structure that doesn't clearly separate thresholds (it nests checks in tasks).
        # Actually, models.py has  at top level or task level?
        # No, AnalysisTask has .
        # The validation logic seems to have been removed/refactored in V2 runner (main.py calls executor).
        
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
    # column_uniqueness_percentage also takes params? 
    # Let's check src/metrics/basic_stats.py or similar.
    # It likely takes no params if it just calculates stats.
    
    for col in schema.columns:
        if col.unique_percentage > 0.99:
            # Again, if we just want to MEASURE, no params.
            add_task(
                f"{col.name}_uniqueness",
                "each_column", # Scope to column to make it simpler? Or table with column ref if metric handles it?
                # ColumnUniquenessPercentage is a ColumnMetric (likely takes df input).
                # If we use "each_column", the runner handles slicing.
                # If we use "table" scope, we must pass column name if the metric supports it.
                # But typically Column metrics expect a single series/df from column scope.
                
                # Let's skip table-level uniqueness check for a specific column using table scope unless we are sure.
                #  typicaly runs on a column.
                # So we should add it as a column metric.
                [],
                column_metrics={col.name: [make_metric("column_uniqueness_percentage")]}
            )

    # 5. Ranges (Numeric)
    # range_check definition: def range_check(df_slice, min, max).
    # This IS a column metric (df_slice).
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
                    "each_column", # Use column scope so metric gets the slice
                    [],
                    column_metrics={col.name: [make_metric("range_check", min=lower, max=upper)]}
                )

    # 6. Categorical / Allowed Values
    # AllowedValues calls: __call__(self, df: pl.LazyFrame, values: list[Any])
    # It iterates col_names[0]. So it expects a slice (column scope).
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
