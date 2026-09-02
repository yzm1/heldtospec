"""Docstring examples must not document behaviour the code does not have.

Nothing ran the `>>>` examples. `test_metric_result.py` guards exactly one
module, and everything else rotted unwatched: of 111 examples across the
package, 8 ran and printed something other than what they documented.

  * `parse_metric_spec` showed `("row_count", {})` where Python prints
    `('row_count', {})`.
  * `validate_metric_parameters` used `# No error - ...` comments in the
    expected-output position, and documented an exception message
    ("missing required parameter: 'pattern'") that the code does not raise
    ("missing required parameter(s): ['pattern']"). It also omitted that the
    metric registry must be loaded first, without which every name is
    unknown.
  * `log_data_info` and `log_execution` documented `INFO:` lines that go to
    the logger and never to stdout, so the examples asserted output that
    could not arrive. `log_execution` also used `>>>` for its continuation
    lines, which is not valid doctest syntax.
  * `infer_json_prefix` documented a return value it does not print.
  * `TestMetricBuilder` chained a call whose return value prints a repr the
    example did not expect.

The convention that came out of fixing them, and that this test enforces:

    `>>>` means the example is executed and checked. An example that cannot
    run -- because it needs a file, a config, or a placeholder that does not
    exist -- is written as a plain `.. code-block:: python` instead.

That convention is what makes rot detectable. Without it a broken example
and an illustrative one look identical, and neither can be told from the
other by a machine.
"""

import doctest
import importlib
import logging
import pkgutil

import pytest

import heldtospec

#: Docstrings whose examples use `>>>` but cannot execute.
#:
#: Empty, and worth keeping empty: every `>>>` example in the package now
#: runs and is checked. It started at twelve entries. Five were made runnable
#: (the `testing` helpers), four more followed (`config.utils`,
#: `metrics.temporal`, `metrics.schema_checks`), and three became plain
#: blocks for reasons that are stated where they sit -- `heldtospec.api` needs a
#: config on disk (its executed twin is `docs/LIBRARY_USAGE.md`),
#: `ingest.duckdb` needs an optional dependency and a database file, and
#: `stable.register` would leave a metric in the process-wide registry, which
#: this repository already has tests sensitive to.
#:
#: An entry here is a `>>>` example nothing verifies. Adding one should be a
#: deliberate act with a reason, not a side effect of writing a docstring.
KNOWN_UNRUNNABLE: set[str] = set()


class _Classifier(doctest.DocTestRunner):
    """Separates "printed the wrong thing" from "could not run at all".

    The two are different problems and only the first is unambiguously a
    defect, so collapsing them into one failure count -- which is all
    `testmod` reports -- would make the useful signal unreadable.
    """

    def __init__(self) -> None:
        super().__init__(verbose=False)
        self.wrong_output: list[str] = []
        self.did_not_run: set[str] = set()

    def report_failure(self, out, test, example, got):  # type: ignore[no-untyped-def]
        self.wrong_output.append(
            f"{test.name}: {example.source.strip()}\n"
            f"    documented: {example.want.strip()!r}\n"
            f"    actual:     {got.strip()!r}"
        )

    def report_unexpected_exception(self, out, test, example, exc_info):  # type: ignore[no-untyped-def]
        self.did_not_run.add(test.name)


@pytest.fixture(scope="module")
def classified():
    logging.disable(logging.CRITICAL)
    try:
        runner = _Classifier()
        for info in pkgutil.walk_packages(heldtospec.__path__, "heldtospec."):
            try:
                module = importlib.import_module(info.name)
            except Exception:
                continue  # optional dependency absent; not this test's concern
            for test in doctest.DocTestFinder().find(module):
                if test.examples:
                    runner.run(test, out=lambda _: None)
        return runner
    finally:
        logging.disable(logging.NOTSET)


def test_no_docstring_example_documents_the_wrong_output(classified):
    """The hard gate: an example that runs must print what it claims."""
    assert not classified.wrong_output, (
        f"{len(classified.wrong_output)} docstring example(s) document output "
        "the code does not produce:\n\n" + "\n\n".join(classified.wrong_output)
    )


def test_no_new_unrunnable_examples_are_added(classified):
    """New `>>>` examples must be executable, or be plain blocks instead."""
    new = classified.did_not_run - KNOWN_UNRUNNABLE
    assert not new, (
        "New docstring example(s) use `>>>` but cannot run: "
        f"{sorted(new)}. Either make the example executable, or write it as a "
        "plain `.. code-block:: python` so it is not mistaken for a verified one."
    )


def test_the_unrunnable_allowlist_does_not_go_stale(classified):
    """A fixed example must leave the list, or the list stops meaning anything."""
    fixed = KNOWN_UNRUNNABLE - classified.did_not_run
    assert not fixed, (
        f"These now run and should be removed from KNOWN_UNRUNNABLE: {sorted(fixed)}"
    )
