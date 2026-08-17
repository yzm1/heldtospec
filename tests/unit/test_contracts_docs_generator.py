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
    from quivra.contracts.docs_generator import generate_markdown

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
    from quivra.contracts.models import (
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
        from quivra.contracts.docs_generator import _cell

        assert _cell("a | pipe") == "a \\| pipe"

    def test_none_becomes_empty(self):
        from quivra.contracts.docs_generator import _cell

        assert _cell(None) == ""

    def test_newlines_collapse_to_spaces(self):
        from quivra.contracts.docs_generator import _cell

        assert _cell("one\ntwo\r\nthree\rfour") == "one two three four"
