# src/heldtospec/contracts/docs_generator.py
"""
Generate human-readable documentation from contract definitions.

This module provides functions to convert contract YAML files into
formatted markdown documentation suitable for data catalogs,
wikis, or documentation sites.
"""

from typing import TextIO

from .models import ContractDefinition


def _cell(value: object) -> str:
    """Make a value safe to place in a markdown table cell.

    Column names and descriptions come from the contract, so pipes and
    newlines in them are ordinary - and both break the table. A description
    reading "a | pipe" added a phantom column, and one containing a newline
    split the row in half::

        '| `amount|evil` | float | ✓ |  | a | pipe |'      <- 9 cells
        '| `notes` | string | ✓ |  | line one'             <- 6 cells
        'line two |'

    against a 7-cell header, so the rendered table silently misattributed
    every value after the break.
    """
    text = "" if value is None else str(value)
    return (
        text.replace("|", "\\|")
        .replace("\r\n", " ")
        .replace("\n", " ")
        .replace("\r", " ")
    )


def generate_markdown(contract: ContractDefinition, output_stream: TextIO) -> None:
    """
    Generate markdown documentation from a contract definition.

    Args:
        contract: The contract definition to document
        output_stream: File-like object to write the markdown to
    """
    write = output_stream.write

    # Title
    write(f"# {contract.name}\n\n")

    # Metadata
    write(f"**Version:** {contract.version}\n\n")

    if contract.description:
        write(f"{contract.description}\n\n")

    # Ownership
    if contract.owner:
        write("## Ownership\n\n")
        write(f"**Team:** {contract.owner.team}\n\n")
        if contract.owner.email:
            write(f"**Email:** {contract.owner.email}\n\n")
        if contract.owner.slack:
            write(f"**Slack:** {contract.owner.slack}\n\n")

    # Consumers
    if contract.consumers:
        write("## Consumers\n\n")
        for consumer in contract.consumers:
            write(f"- **{consumer.team}**")
            if consumer.use_case:
                write(f": {consumer.use_case}")
            write("\n")
        write("\n")

    # Schema
    write("## Schema\n\n")
    write("| Column | Type | Nullable | Unique | Description |\n")
    write("|--------|------|----------|--------|-------------|\n")

    for col in contract.data_schema.columns:
        nullable = "✓" if col.nullable else "✗"
        unique = "✓" if col.unique else ""

        write(
            f"| `{_cell(col.name)}` | {_cell(col.type)} | {nullable} | {unique} "
            f"| {_cell(col.description)} |\n"
        )

    write("\n")

    # Constraints
    has_constraints = any(
        col.allowed_values or col.constraints or col.references
        for col in contract.data_schema.columns
    )

    if has_constraints:
        write("## Column Constraints\n\n")

        for col in contract.data_schema.columns:
            if not (col.allowed_values or col.constraints or col.references):
                continue

            write(f"### `{col.name}`\n\n")

            if col.references:
                write(f"- **Foreign Key:** References `{col.references}`\n")

            if col.allowed_values:
                write(
                    f"- **Allowed Values:** {', '.join(f'`{v}`' for v in col.allowed_values)}\n"
                )

            if col.constraints:
                # Handle both single constraint and list of constraints
                constraints = (
                    col.constraints
                    if isinstance(col.constraints, list)
                    else [col.constraints]
                )

                for constraint in constraints:
                    if constraint.min is not None:
                        write(f"- **Minimum:** {constraint.min}\n")
                    if constraint.max is not None:
                        write(f"- **Maximum:** {constraint.max}\n")
                    if constraint.regex is not None:
                        write(f"- **Pattern:** `{constraint.regex}`\n")

            write("\n")

    # SLA
    if contract.sla:
        write("## Service Level Agreement (SLA)\n\n")

        if contract.sla.freshness:
            write("### Freshness\n\n")
            write(f"- **Max Age:** {contract.sla.freshness.max_age}\n")
            write(
                f"- **Timestamp Column:** `{contract.sla.freshness.timestamp_column}`\n\n"
            )

        if contract.sla.completeness:
            write("### Completeness\n\n")
            if contract.sla.completeness.min_rows is not None:
                write(f"- **Minimum Rows:** {contract.sla.completeness.min_rows:,}\n")
            if contract.sla.completeness.max_null_percentage is not None:
                write(
                    f"- **Max Null %:** {contract.sla.completeness.max_null_percentage * 100:.1f}%\n"
                )
            write("\n")

        if contract.sla.quality:
            # Flagged, not hidden. Everything else in this section is turned
            # into a check by contracts/mapper.py; `min_validity` is not, and
            # presenting the two the same way is how a contract came to publish
            # a guarantee nothing tested.
            write("### Quality\n\n")
            write(
                f"- **Minimum Validity:** "
                f"{contract.sla.quality.min_validity * 100:.1f}% "
                f"*(not enforced - heldtospec has no validity metric; express this "
                f"as column constraints if it must be checked)*\n\n"
            )

    # Checks
    if contract.checks:
        write("## Data Quality Checks\n\n")

        for check in contract.checks:
            write(f"### {check.name}\n\n")

            if check.expr:
                write(f"**Expression:** `{check.expr}`\n\n")
            elif check.metric:
                write(f"**Metric:** `{check.metric}`\n\n")

    # Footer
    write("---\n\n")
    write("*Generated by HeldToSpec Contract Documentation Generator*\n")
