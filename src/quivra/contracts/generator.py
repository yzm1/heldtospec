from typing import Any, Dict

from quivra.infer import ColumnProfile, InferenceStrategy, InferredSchema

from .models import (
    ColumnConstraint,
    ColumnDefinition,
    CompletenessSLA,
    ContractDefinition,
    Owner,
    QualitySLA,
    SchemaDefinition,
    SLADefinition,
)


def generate_contract(
    schema: InferredSchema,
    name: str = "dataset_name",
    team_name: str = "Data Team",
    strictness: str = "moderate",
) -> ContractDefinition:
    """
    Generates a Data Contract from an inferred schema.
    """

    # 1. Determine thresholds
    if strictness == "strict":
        null_tolerance = 0.0
    elif strictness == "relaxed":
        null_tolerance = 0.05
    else:
        null_tolerance = 0.01

    columns = []

    for col in schema.columns:
        # Map generic type to string
        # ColumnProfile.inferred_type is already generic "string", "integer" etc.

        constraints = None

        # Ranges
        if (
            col.inferred_type in ("integer", "float")
            and col.min_value is not None
            and col.max_value is not None
        ):
            # Add buffer
            val_range = col.max_value - col.min_value
            buffer = val_range * 0.1  # Moderate buffer
            if strictness == "strict":
                buffer = 0
            elif strictness == "relaxed":
                buffer = val_range * 0.2

            constraints = ColumnConstraint(
                min=col.min_value - buffer, max=col.max_value + buffer
            )

        # Nullability
        # If null_percentage == 0, we can mark as not nullable if stricter
        is_nullable = col.nullable
        if strictness == "strict" and col.null_percentage == 0:
            is_nullable = False

        columns.append(
            ColumnDefinition(
                name=col.name,
                type=col.inferred_type,
                nullable=is_nullable,
                unique=(col.unique_percentage > 0.99),  # >99% -> Unique
                allowed_values=col.allowed_values,
                constraints=constraints,
            )
        )

    contract_schema = SchemaDefinition(columns=columns)

    # Basic SLA
    sla = SLADefinition(
        completeness=CompletenessSLA(
            min_rows=int(schema.row_sample_size * 0.8)
            if schema.columns
            else 0,  # Expect at least 80% of current volume?
            max_null_percentage=null_tolerance,
        ),
        quality=QualitySLA(min_validity=0.999 if strictness == "strict" else 0.99),
    )

    return ContractDefinition(
        name=name,
        version="0.0.1",
        description=f"Auto-generated contract for {name}",
        owner=Owner(team=team_name),
        schema=contract_schema,
        sla=sla,
    )
