from typing import Any, Dict

from quivra.infer import ColumnProfile, InferenceStrategy, InferredSchema

from .models import (
    ColumnConstraint,
    ColumnDefinition,
    CompletenessSLA,
    ContractDefinition,
    Owner,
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

    # 1. Determine thresholds.
    #
    # The null tolerance used to be a constant - 0.0 / 0.01 / 0.05 by
    # strictness - regardless of the data being profiled. So `contract init` on
    # a column that is half null produced a contract asserting the opposite of
    # what it had just measured:
    #
    #   observed null fraction per column: {'id': 0.0, 'amount': 0.5}
    #   sla:
    #     completeness:
    #       max_null_percentage: 0.01
    #
    # A generated contract that its own source data violates. It went unnoticed
    # because nothing enforced the field (see contracts/mapper.py), so the
    # false claim was published in the docs and never tested against reality.
    #
    # Strictness now means how much headroom to allow *beyond what was
    # observed*, which is the only reading under which "strict" is meaningful.
    observed_null = max((col.null_percentage for col in schema.columns), default=0.0)
    headroom = {"strict": 0.0, "relaxed": 0.05}.get(strictness, 0.01)
    null_tolerance = min(1.0, observed_null + headroom)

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

        # `ColumnConstraint.regex` exists and `contracts/mapper.py` turns it
        # into a `regex_match` check, but nothing ever set it - so a detected
        # pattern was dropped on the way into the contract too.
        elif col.pattern_regex:
            constraints = ColumnConstraint(regex=col.pattern_regex)

        # Nullability
        # If null_percentage == 0, we can mark as not nullable if stricter
        is_nullable = col.nullable
        if strictness == "strict" and col.null_percentage == 0:
            is_nullable = False

        is_unique = col.unique_percentage > 0.99  # >99% -> Unique

        # A near-unique column is not an enum. Copying `allowed_values` for one
        # produced a contract that contradicted itself:
        #
        #   - name: id
        #     unique: true
        #     allowed_values: [1, 2, 3, 4, 5, 6]
        #
        # "every value must be distinct" plus "every value must come from these
        # six" caps the table at six rows for the life of the contract. The
        # profiler offers `allowed_values` for any column with <= 50 distinct
        # values when the sample has under 100 rows (see infer/enums.py), which
        # is exactly the case where a primary key looks categorical.
        allowed_values = None if is_unique else col.allowed_values

        columns.append(
            ColumnDefinition(
                name=col.name,
                type=col.inferred_type,
                nullable=is_nullable,
                unique=is_unique,
                allowed_values=allowed_values,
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
        # No `quality=` block. `min_validity` has no counterpart in quivra's
        # metric vocabulary - there is no validity metric and no definition of
        # what validity would mean across arbitrary columns - so emitting it
        # put an unverifiable promise into every generated contract, published
        # in the docs beside the guarantees that are real. A hand-written
        # contract may still set it; `contract_to_checks` warns that it is not
        # enforced.
    )

    return ContractDefinition(
        name=name,
        version="0.0.1",
        description=f"Auto-generated contract for {name}",
        owner=Owner(team=team_name),
        schema=contract_schema,
        sla=sla,
    )
