"""The Python examples in `CUSTOM_METRICS.md` must still work.

`LIBRARY_USAGE.md` has its nine blocks executed by
`test_library_usage_examples_run.py`; this file is the largest body of
documented Python in the repository -- 29 blocks -- and only two of its
sections were reached by any test. It is the plugin-authoring guide, so a
stale example here is the first thing a third-party extension author copies.

Measured before writing this: 25 of the 29 ran. Of the four that did not,
three are illustrations rather than programs -- the `@register` signature, the
shape a metric function follows, and a pytest module importing the reader's own
`my_metrics`. Those now say so in the document itself, and are skipped by that
marker rather than by an index that would silently shift when a block is added.

The fourth was a real defect: the `MetricCategory` example annotated
`df: pl.LazyFrame -> MetricResult` while importing neither. Annotations are
evaluated at definition time before 3.14, so copying that block raised
`NameError` on every supported Python. The imports are now in the block.

Blocks run in document order against one shared namespace, as a reader meets
them. `registry_cleanup` is required because these examples register metrics
for real, and one of them deliberately carries the name of a built-in.
"""

import re
import textwrap
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCUMENT = REPO_ROOT / "docs" / "CUSTOM_METRICS.md"
ILLUSTRATION = "Not a runnable example"


def _blocks() -> list[str]:
    text = DOCUMENT.read_text(encoding="utf-8")
    return [
        textwrap.dedent(block)
        for block in re.findall(r"```python\n(.*?)```", text, flags=re.DOTALL)
    ]


def test_the_document_still_holds_examples():
    """A regex that stopped matching would make every other test here vacuous."""
    blocks = _blocks()

    assert len(blocks) >= 25, f"only {len(blocks)} python blocks found"


def test_every_runnable_example_executes(registry_cleanup):
    runnable = [block for block in _blocks() if ILLUSTRATION not in block]
    assert runnable, "no runnable examples were selected"

    namespace: dict[str, object] = {"__name__": "custom_metrics_examples"}
    for position, block in enumerate(runnable):
        source = compile(block, f"<CUSTOM_METRICS.md block {position}>", "exec")
        exec(source, namespace)  # noqa: S102 - executing the documentation is the test


def test_illustrations_are_marked_rather_than_counted():
    """The skip is a statement in the document, not a list of indices here."""
    marked = [block for block in _blocks() if ILLUSTRATION in block]

    assert len(marked) == 3, [block.splitlines()[0] for block in marked]
