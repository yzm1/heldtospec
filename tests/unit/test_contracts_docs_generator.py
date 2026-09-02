"""The contract docs generator must not corrupt its own markdown table.

Column names and descriptions come from the contract, so pipes and newlines in
them are ordinary - and both broke the schema table. Against a 7-cell header::

    '| `amount|evil` | float | ✓ |  | a | pipe |'      <- 9 cells
    '| `notes` | string | ✓ |  | line one'             <- 6 cells
    'line two |'

A pipe added a phantom column and a newline split the row in half, so every
value after the break was silently misattributed to the wrong column - in a
document written to be published to a data catalog.
"""

import io
import re

import pytest


def _render(contract) -> str:
    from heldtospec.contracts.docs_generator import generate_markdown

    buf = io.StringIO()
    generate_markdown(contract, buf)
    return buf.getvalue()


def _schema_table(doc: str) -> list[str]:
    start = doc.index("| Column |")
    table = doc[start : doc.index("\n\n", start)]
    return [line for line in table.splitlines() if line.strip().startswith("|")]


def _cells(row: str) -> int:
    """Count cells, ignoring escaped pipes."""
    return len(re.split(r"(?<!\\)\|", row))


def _contract(columns):
    from heldtospec.contracts.models import (
        ColumnDefinition,
        ContractDefinition,
        SchemaDefinition,
    )

    return ContractDefinition(
        name="sales",
        version="1.0",
        schema=SchemaDefinition(columns=[ColumnDefinition(**spec) for spec in columns]),
    )


class TestTheTableStaysWellFormed:
    @pytest.mark.parametrize(
        "spec",
        [
            {"name": "amount|evil", "type": "float"},
            {"name": "amount", "type": "float", "description": "a | pipe"},
            {"name": "amount", "type": "float", "description": "line one\nline two"},
            {"name": "amount", "type": "float", "description": "crlf\r\nsplit"},
            {"name": "amount", "type": "str|int", "description": "union type"},
        ],
    )
    def test_every_row_has_the_same_number_of_cells(self, spec):
        rows = _schema_table(_render(_contract([spec])))
        counts = [_cells(row) for row in rows]
        assert len(set(counts)) == 1, f"ragged table: {counts}\n" + "\n".join(rows)

    def test_a_newline_does_not_split_the_row(self):
        rows = _schema_table(
            _render(
                _contract(
                    [{"name": "notes", "type": "string", "description": "one\ntwo"}]
                )
            )
        )
        # header + separator + exactly one column row
        assert len(rows) == 3, f"a description split the table into {len(rows)} rows"
        assert "one two" in rows[2]

    def test_ordinary_content_is_not_mangled(self):
        """Escaping must not damage normal output."""
        doc = _render(
            _contract(
                [
                    {
                        "name": "customer_id",
                        "type": "integer",
                        "description": "Unique customer identifier",
                    }
                ]
            )
        )
        assert "`customer_id`" in doc
        assert "Unique customer identifier" in doc
        assert "\\" not in doc.split("## Schema")[1].split("\n\n")[0]


class TestCellHelper:
    def test_a_pipe_becomes_a_markdown_escape(self):
        from heldtospec.contracts.docs_generator import _cell

        assert _cell("a | pipe") == "a \\| pipe"

    def test_none_becomes_empty(self):
        from heldtospec.contracts.docs_generator import _cell

        assert _cell(None) == ""

    def test_newlines_collapse_to_spaces(self):
        from heldtospec.contracts.docs_generator import _cell

        assert _cell("one\ntwo\r\nthree\rfour") == "one two three four"


# `generate_markdown` is almost entirely optional sections, and every one of
# them was unexecuted: branch coverage for this module was 14.3%, the lowest
# in `src/heldtospec`. The tests above cover `_cell` and the schema table; these
# cover the rest, because a published contract document that silently drops
# its SLA or its ownership is wrong in a way nothing else would catch.


def _full_contract():
    from heldtospec.contracts.models import (
        ColumnConstraint,
        ColumnDefinition,
        CompletenessSLA,
        Consumer,
        ContractCheck,
        ContractDefinition,
        FreshnessSLA,
        Owner,
        QualitySLA,
        SchemaDefinition,
        SLADefinition,
    )

    return ContractDefinition(
        name="sales",
        version="2.1",
        description="Daily sales facts.",
        owner=Owner(team="Data Platform", email="dp@example.com", slack="#data"),
        consumers=[
            Consumer(team="Finance", use_case="revenue reporting"),
            Consumer(team="ML"),
        ],
        schema=SchemaDefinition(
            columns=[
                ColumnDefinition(name="id", type="int", nullable=False, unique=True),
                ColumnDefinition(
                    name="amount",
                    type="float",
                    constraints=ColumnConstraint(min=0, max=1_000_000),
                ),
                ColumnDefinition(
                    name="status", type="str", allowed_values=["new", "paid"]
                ),
                ColumnDefinition(name="cust", type="int", references="customers.id"),
            ]
        ),
        sla=SLADefinition(
            freshness=FreshnessSLA(max_age="24h", timestamp_column="updated_at"),
            completeness=CompletenessSLA(min_rows=1_000_000, max_null_percentage=0.05),
            quality=QualitySLA(min_validity=0.995),
        ),
        checks=[
            ContractCheck(name="amount_positive", expr="amount > 0"),
            ContractCheck(name="rows", metric="row_count"),
        ],
    )


class TestEveryOptionalSectionIsRendered:
    @pytest.mark.parametrize(
        "fragment",
        [
            "## Ownership",
            "**Team:** Data Platform",
            "**Email:** dp@example.com",
            "**Slack:** #data",
            "## Consumers",
            "- **Finance**: revenue reporting",
            "## Column Constraints",
            "- **Foreign Key:** References `customers.id`",
            "- **Allowed Values:** `new`, `paid`",
            "## Service Level Agreement (SLA)",
            "### Freshness",
            "- **Max Age:** 24h",
            "### Completeness",
            "### Quality",
            "## Data Quality Checks",
            "**Expression:** `amount > 0`",
            "**Metric:** `row_count`",
        ],
    )
    def test_the_fragment_appears(self, fragment):
        assert fragment in _render(_full_contract())

    def test_a_consumer_without_a_use_case_renders_bare(self):
        doc = _render(_full_contract())

        assert "- **ML**\n" in doc

    def test_a_check_names_its_expression_or_its_metric_but_not_both(self):
        """`expr` wins; `metric` is the `elif`. Both rendering would be a lie."""
        doc = _render(_full_contract())
        section = doc.split("### amount_positive", 1)[1].split("###", 1)[0]

        assert "**Expression:**" in section
        assert "**Metric:**" not in section


class TestNumbersAreRenderedInTheUnitsTheyAreRead:
    def test_a_null_fraction_is_published_as_a_percentage(self):
        """`max_null_percentage` is a fraction 0-1 in the model.

        A reader of the document sees a percentage, so 0.05 must publish as
        5.0% and not as 0.05%. The model carries its own scar about this
        field: `max_null_percentage: 50` once became a limit of 5000 against a
        metric reporting 0-100, so the SLA could never be violated.
        """
        assert "- **Max Null %:** 5.0%\n" in _render(_full_contract())

    def test_a_row_count_is_grouped_for_reading(self):
        assert "- **Minimum Rows:** 1,000,000\n" in _render(_full_contract())

    def test_a_validity_fraction_is_published_as_a_percentage(self):
        assert "**Minimum Validity:** 99.5%" in _render(_full_contract())


def test_the_unenforced_validity_guarantee_is_labelled_as_such():
    """The caveat is the feature, and it is one edit away from disappearing.

    Everything else in the SLA section becomes a check via `contracts/mapper.py`.
    `min_validity` does not -- there is no validity metric -- and presenting it
    like the others is how a contract came to publish a guarantee nothing
    tested. Rendering the number without the caveat would restore exactly that
    defect, and would look completely reasonable in a diff.
    """
    doc = _render(_full_contract())

    assert "not enforced" in doc
    assert "no validity metric" in doc


class TestAbsentSectionsDoNotAppear:
    """A heading with nothing under it is worse than no heading."""

    @pytest.mark.parametrize(
        "heading",
        [
            "## Ownership",
            "## Consumers",
            "## Column Constraints",
            "## Service Level Agreement (SLA)",
            "## Data Quality Checks",
        ],
    )
    def test_the_heading_is_absent_for_a_minimal_contract(self, heading):
        doc = _render(_contract([{"name": "id", "type": "int"}]))

        assert heading not in doc

    def test_the_sections_that_always_appear_still_do(self):
        doc = _render(_contract([{"name": "id", "type": "int"}]))

        assert doc.startswith("# sales\n")
        assert "**Version:** 1.0" in doc
        assert "## Schema" in doc
        assert doc.rstrip().endswith(
            "*Generated by HeldToSpec Contract Documentation Generator*"
        )


def test_a_list_of_constraints_on_one_column_renders_each():
    """`constraints` is a single object or a list; only one shape was exercised."""
    from heldtospec.contracts.models import (
        ColumnConstraint,
        ColumnDefinition,
        ContractDefinition,
        SchemaDefinition,
    )

    contract = ContractDefinition(
        name="sales",
        version="1.0",
        schema=SchemaDefinition(
            columns=[
                ColumnDefinition(
                    name="code",
                    type="str",
                    constraints=[
                        ColumnConstraint(min=1),
                        ColumnConstraint(regex="^[A-Z]+$"),
                    ],
                )
            ]
        ),
    )

    doc = _render(contract)

    assert "- **Minimum:** 1.0\n" in doc
    assert "- **Pattern:** `^[A-Z]+$`\n" in doc
