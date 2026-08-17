"""The Rich progress adapter, and the fact that nothing wires it up.

`evaluator.py` calls `on_progress(current, total)` and this module exists to
render those calls, but no CLI flag or call site connects them - so quivra
shows no progress on a long run despite both halves existing. The adapter
itself works, which these tests establish, so wiring it is a small job rather
than a rewrite.

The description is rendered by Rich as markup, and the obvious description for
this adapter is a filename::

    Profiling a[/b]c.csv     -> MarkupError
    Loading [red]data[/red]  -> silently mangled

Note `Text` does not help here: the default progress column formats the
description into a markup string, so a Text object is just stringified.
`markup.escape` is what works.
"""

import contextlib
import io

import pytest
from rich.console import Console
from rich.progress import Progress

from quivra.cli.progress_adapter import RichProgressAdapter, SimpleProgressPrinter


def _render(description: str, updates) -> str:
    buf = io.StringIO()
    with Progress(console=Console(file=buf, width=160, no_color=True)) as progress:
        adapter = RichProgressAdapter(progress, description)
        for current, total in updates:
            adapter.callback(current, total)
    return buf.getvalue()


class TestAdapterWorks:
    def test_a_known_total_reaches_completion(self):
        out = _render("Evaluating", [(i, 5) for i in range(1, 6)])
        assert "Evaluating" in out
        assert "100%" in out

    def test_an_unknown_total_does_not_crash(self):
        """evaluator.py passes -1 when the slice count is not known ahead."""
        out = _render("Scanning", [(i, -1) for i in range(1, 4)])
        assert "Scanning" in out

    def test_the_task_is_created_once(self):
        buf = io.StringIO()
        with Progress(console=Console(file=buf, width=160, no_color=True)) as progress:
            adapter = RichProgressAdapter(progress, "Work")
            adapter.callback(1, 3)
            first = adapter._task_id
            adapter.callback(2, 3)
            assert adapter._task_id == first
            assert len(progress.tasks) == 1


class TestDescriptionIsNotMarkup:
    @pytest.mark.parametrize(
        "description",
        [
            "Profiling a[/b]c.csv",
            "Loading [red]data[/red]",
            "Reading [bogus tag]",
            "Scanning col[0]",
        ],
    )
    def test_hostile_descriptions_render_literally(self, description):
        out = _render(description, [(1, 2)])
        assert description in out, f"{description!r} was mangled or raised"

    def test_an_ordinary_description_is_unchanged(self):
        assert "Evaluating slices" in _render("Evaluating slices", [(1, 2)])


class TestSimpleProgressPrinter:
    def test_it_prints_at_the_configured_interval(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            printer = SimpleProgressPrinter("Working", print_every=2)
            for i in range(1, 7):
                printer.callback(i, 6)
        lines = buf.getvalue().strip().splitlines()
        assert lines
        assert "6/6 (100.0%)" in lines[-1]

    def test_an_unknown_total_is_reported_as_a_count(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            printer = SimpleProgressPrinter("Working", print_every=1)
            printer.callback(3, -1)
        assert "3 items processed" in buf.getvalue()


def test_nothing_wires_the_adapter_to_the_pipeline():
    """Documents the gap rather than asserting it is fine.

    If a --progress flag is ever added, this test should be updated to assert
    the wiring instead of its absence.
    """
    import inspect

    from quivra.cli import main as main_mod

    assert "RichProgressAdapter" not in inspect.getsource(main_mod), (
        "the adapter is wired up now - update this test to assert the wiring"
    )
