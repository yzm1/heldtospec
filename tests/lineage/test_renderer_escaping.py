"""Lineage graph labels are user data and must be escaped.

Node labels are dataset, task, metric and file names taken from the config, so
brackets, parens and quotes in them are ordinary. Both renderers pasted them in
raw, and both formats end a label at exactly those characters::

    n0[(ds "quoted")]    <- stray quotes in a bare Mermaid label
    n1[(ds [bracket])]   <- the ']' closes the node early
    n2[(ds (paren))]     <- the ')' closes the node early

    n0 [label="ds "quoted"", ...]   <- a DOT parser reads label="ds " and then
                                       hits a syntax error

The node *ids* were sanitised all along; only the labels were not - which is
the easy half to miss, because the graph still renders for well-behaved names.
"""

import re

import pytest

HOSTILE = [
    'ds "quoted"',
    "ds [bracket]",
    "ds (paren)",
    "ds {brace}",
    "ds|pipe",
    "ds -- dashes; semicolon",
]


def _graph(labels):
    from heldtospec.lineage.models import LineageGraph, Node, NodeType

    graph = LineageGraph()
    for index, label in enumerate(labels):
        graph.add_node(Node(id=f"n{index}", label=label, type=NodeType.DATASET))
    return graph


def _dot_label(line: str) -> str | None:
    """What a DOT parser would read as the label value."""
    match = re.search(r'label="((?:[^"\\]|\\.)*)"', line)
    return match.group(1) if match else None


class TestDotEscaping:
    @pytest.mark.parametrize("label", HOSTILE)
    def test_the_whole_label_survives_parsing(self, label):
        from heldtospec.lineage.renderers.dot import DotRenderer

        output = DotRenderer(_graph([label])).render()
        line = next(
            line
            for line in output.splitlines()
            if "label=" in line and "fontname" not in line
        )
        parsed = _dot_label(line)
        assert parsed is not None, f"no parseable label in: {line}"
        # The parsed value, with DOT's backslash escapes undone, is the original.
        assert parsed.replace('\\"', '"').replace("\\\\", "\\") == label

    def test_an_ordinary_label_is_not_mangled(self):
        from heldtospec.lineage.renderers.dot import DotRenderer

        output = DotRenderer(_graph(["customer_events"])).render()
        assert 'label="customer_events"' in output

    def test_a_backslash_is_escaped(self):
        from heldtospec.lineage.renderers.dot import DotRenderer

        output = DotRenderer(_graph([r"c:\path\to"])).render()
        line = next(
            line
            for line in output.splitlines()
            if "label=" in line and "fontname" not in line
        )
        assert _dot_label(line) is not None


class TestMermaidEscaping:
    @pytest.mark.parametrize("label", HOSTILE)
    def test_the_label_is_quoted(self, label):
        from heldtospec.lineage.renderers.mermaid import MermaidRenderer

        output = MermaidRenderer(_graph([label])).render()
        line = next(
            line for line in output.splitlines() if line.strip().startswith("n0")
        )
        # A quoted label is what makes brackets and parens inert.
        assert '"' in line, line
        assert line.strip().startswith('n0[("'), line

    def test_a_quote_becomes_the_documented_entity(self):
        from heldtospec.lineage.renderers.mermaid import MermaidRenderer

        output = MermaidRenderer(_graph(['ds "quoted"'])).render()
        assert "#quot;" in output
        # No bare quote survives inside the label itself.
        line = next(
            line for line in output.splitlines() if line.strip().startswith("n0")
        )
        inner = line.strip()[len('n0[("') : -len('")]')]
        assert '"' not in inner

    def test_an_ordinary_label_is_not_mangled(self):
        from heldtospec.lineage.renderers.mermaid import MermaidRenderer

        output = MermaidRenderer(_graph(["customer_events"])).render()
        assert 'n0[("customer_events")]' in output

    @pytest.mark.parametrize("label", HOSTILE)
    def test_the_node_count_is_unchanged(self, label):
        """A label that closes its node early would produce stray tokens."""
        from heldtospec.lineage.renderers.mermaid import MermaidRenderer

        output = MermaidRenderer(_graph([label, "second"])).render()
        node_lines = [
            line for line in output.splitlines() if line.strip().startswith("n")
        ]
        assert len(node_lines) == 2, node_lines


def test_the_cli_renders_a_hostile_config_in_both_formats(tmp_path):
    """End to end, through the real command."""
    import subprocess
    import sys

    import polars as pl

    pl.DataFrame({"v": [1, 2, 3]}).write_csv(tmp_path / "x.csv")
    config = tmp_path / "c.yaml"
    config.write_text(
        f"""sources:
  - name: 'sales "quoted" [ds]'
    files: [{{alias: main, path: {tmp_path}/x.csv}}]
validate:
  - name: 'task (paren) -- x'
    dataset: 'sales "quoted" [ds]'
    scope: each_column
    checks: [row_count]
""",
        encoding="utf-8",
    )
    for fmt in ("dot", "mermaid"):
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "heldtospec.cli.main",
                "lineage",
                "show",
                "-c",
                str(config),
                "--format",
                fmt,
            ],
            capture_output=True,
            text=True,
            timeout=180,
        )
        assert result.returncode == 0, result.stderr[-400:]
        if fmt == "dot":
            for line in result.stdout.splitlines():
                if "label=" in line and "fontname" not in line:
                    assert _dot_label(line) is not None, line
