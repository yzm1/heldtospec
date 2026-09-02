"""The diff renderer must not interpret data as markup, or emit invalid JSON.

Column names come out of the user's files, so brackets in them are ordinary.
They were interpolated straight into Rich markup strings, which both
misreported and crashed::

    [red]evil[/red]        -> MISREPORTED  shown as 'evil'
    [bogus tag]            -> MISREPORTED  shown as ''
    a[/b]c                 -> MarkupError: closing tag '[/b]' at position 1
                              doesn't match any open tag

And `--format json` emitted bare `Infinity`/`NaN` for non-finite stats, which
Python's own `loads` accepts but which is invalid per RFC 8259.
"""

import io
import json

import polars as pl
import pytest
from rich.console import Console

from heldtospec.cli.diff_renderer import render_diff
from heldtospec.diff.models import (
    ColumnChange,
    ColumnStatsDiff,
    DiffResult,
    NumericStatDiff,
    SchemaDiff,
    StatsDiff,
)

HOSTILE_NAMES = [
    "[red]evil[/red]",
    "[/close_without_open]",
    "[bogus tag]",
    "col[0]",
    "a[/b]c",
    "[bold]x",
]


def _render(result, **kwargs) -> str:
    buf = io.StringIO()
    render_diff(result, Console(file=buf, width=200, no_color=True), **kwargs)
    return buf.getvalue()


class TestColumnNamesAreNotMarkup:
    @pytest.mark.parametrize("name", HOSTILE_NAMES)
    def test_added_column_is_rendered_literally(self, name):
        out = _render(
            DiffResult(dataset_name="x", schema_diff=SchemaDiff(added_columns=[name]))
        )
        assert name in out, f"column {name!r} was not rendered literally"

    @pytest.mark.parametrize("name", HOSTILE_NAMES)
    def test_removed_column_is_rendered_literally(self, name):
        out = _render(
            DiffResult(dataset_name="x", schema_diff=SchemaDiff(removed_columns=[name]))
        )
        assert name in out

    @pytest.mark.parametrize("name", HOSTILE_NAMES)
    def test_dataset_name_is_rendered_literally(self, name):
        out = _render(DiffResult(dataset_name=name, schema_diff=SchemaDiff()))
        assert name in out

    def test_type_change_row_is_rendered_literally(self):
        result = DiffResult(
            dataset_name="x",
            schema_diff=SchemaDiff(
                type_changes=[ColumnChange("a[/b]c", "[red]Int64", "Utf8[/red]")]
            ),
        )
        out = _render(result)
        assert "a[/b]c" in out

    def test_stats_column_name_is_rendered_literally(self):
        stats = StatsDiff(
            old_row_count=1,
            new_row_count=1,
            row_count_diff=0,
            row_count_pct=0.0,
            column_diffs={
                "a[/b]c": ColumnStatsDiff(
                    column="a[/b]c",
                    stats=[NumericStatDiff("mean", 1.0, 2.0, 100.0)],
                )
            },
        )
        out = _render(
            DiffResult(dataset_name="x", schema_diff=SchemaDiff(), stats_diff=stats)
        )
        assert "a[/b]c" in out

    def test_ordinary_names_still_render(self):
        """Escaping must not mangle normal output."""
        out = _render(
            DiffResult(
                dataset_name="a.csv vs b.csv",
                schema_diff=SchemaDiff(added_columns=["customer_id"]),
            )
        )
        assert "customer_id" in out
        assert "a.csv vs b.csv" in out


class TestJsonOutputIsValid:
    @staticmethod
    def _strict_loads(text: str):
        start = text.find("{")
        return json.loads(
            text[start:],
            parse_constant=lambda c: (_ for _ in ()).throw(
                ValueError(f"non-standard token: {c}")
            ),
        )

    def test_non_finite_stats_do_not_produce_invalid_json(self):
        stats = StatsDiff(
            old_row_count=1,
            new_row_count=1,
            row_count_diff=0,
            row_count_pct=float("nan"),
            column_diffs={
                "c": ColumnStatsDiff(
                    column="c",
                    stats=[
                        NumericStatDiff("mean", 0.0, float("inf"), float("-inf")),
                    ],
                )
            },
        )
        out = _render(
            DiffResult(dataset_name="x", schema_diff=SchemaDiff(), stats_diff=stats),
            output_format="json",
        )
        self._strict_loads(out)  # must not raise

    def test_the_value_survives_rather_than_being_dropped(self):
        stats = StatsDiff(
            old_row_count=1,
            new_row_count=1,
            row_count_diff=0,
            row_count_pct=float("inf"),
            column_diffs={},
        )
        out = _render(
            DiffResult(dataset_name="x", schema_diff=SchemaDiff(), stats_diff=stats),
            output_format="json",
        )
        assert self._strict_loads(out)["stats_diff"]["row_count_pct"] == "Infinity"

    def test_ordinary_json_is_unchanged(self):
        out = _render(
            DiffResult(dataset_name="x", schema_diff=SchemaDiff(added_columns=["a"])),
            output_format="json",
        )
        assert self._strict_loads(out)["schema_diff"]["added_columns"] == ["a"]

    def test_end_to_end_with_an_infinite_value_in_the_data(self, tmp_path):
        """The reachable path: a column holding inf."""
        from heldtospec.diff.schema import compare_schemas
        from heldtospec.diff.stats import compare_stats

        old = pl.DataFrame({"v": [1.0, 2.0, 3.0]})
        new = pl.DataFrame({"v": [1.0, 2.0, float("inf")]})
        result = DiffResult(
            dataset_name="a vs b",
            schema_diff=compare_schemas(old, new),
            stats_diff=compare_stats(old, new),
        )
        self._strict_loads(_render(result, output_format="json"))
