"""Which public exception classes a caller can actually catch.

`heldtospec.__all__` exports 37 exception classes. Fifteen are raised or caught
somewhere in the package. The other 22 are exported, rendered in the API
reference, and never occur: a caller can write `except heldtospec.SchemaError`
around every call they make and it will never fire.

`OutputWriteError` was the example in this paragraph until it stopped being
true. The Prometheus output caught its own write failures and returned
normally, so a `required: true` output that could not be written exited 0; it
now raises `OutputWriteError`, and this list shrank by one. That is the shape
the list is meant to have -- an entry leaves it when someone gives the
exception a reason to exist, and the test says so rather than the list quietly
going stale.

That is not a bug in itself -- an exception hierarchy is often designed ahead
of the code that raises from it -- but 23 of 37 is most of the surface, and
documenting them, which this repository now does, advertises them. Narrowing
`__all__` is a breaking change and is recorded in ROADMAP.md as a decision.

What this file does meanwhile is stop the set growing by accident. A new
exception added to `__all__` and never raised fails here until someone either
raises it or names it below, which is a decision made once rather than a
default nobody chose.

The distinction is drawn from the source, not from a list: an exception counts
as reachable if the package raises it or catches it. Catching counts because
`except PluginError` around a subclass is how a base class earns its place.
"""

from __future__ import annotations

import inspect
import pathlib
import re

import pytest

import heldtospec

SRC = pathlib.Path(__file__).resolve().parents[2] / "src"

#: Exported, documented, and raised by nothing. Each is a decision waiting to
#: be made -- raise it, or drop it from `__all__` before the first release
#: fixes the public surface.
NEVER_RAISED = {
    "BuilderError",
    "ConfigParseError",
    "ConfigValidationError",
    "DataSourceNotFoundError",
    "DatabaseConnectionError",
    "ExecutionError",
    "MetricExecutionError",
    "MetricNotFoundError",
    "MetricParameterError",
    "MetricTimeoutError",
    "OutputError",
    "OutputSerializationError",
    "QueryExecutionError",
    "ResourceExhaustedError",
    "RetryExhaustedError",
    "S3Error",
    "SchemaError",
    "ScopeConfigError",
    "ScopeIterationError",
    "ThresholdViolationError",
    "UnsupportedFormatError",
    "ViewError",
}


def _public_exceptions() -> list[str]:
    return sorted(
        name
        for name in heldtospec.__all__
        if inspect.isclass(getattr(heldtospec, name, None))
        and issubclass(getattr(heldtospec, name), BaseException)
    )


def _package_source() -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in SRC.rglob("*.py"))


def _is_reachable(name: str, source: str) -> bool:
    raised = re.search(rf"raise {name}\b", source) is not None
    caught = re.search(rf"except [^\n]*\b{name}\b", source) is not None
    return raised or caught


def test_there_are_public_exceptions_to_check():
    """Without this the sweep below can pass having examined nothing."""
    assert len(_public_exceptions()) >= 30, _public_exceptions()


def test_every_public_exception_is_reachable_or_listed():
    source = _package_source()
    unreachable = {
        name for name in _public_exceptions() if not _is_reachable(name, source)
    }

    assert unreachable == NEVER_RAISED, (
        "a public exception is neither raised nor listed as unraised. "
        f"newly unreachable: {sorted(unreachable - NEVER_RAISED)}; "
        f"now reachable, so remove from NEVER_RAISED: "
        f"{sorted(NEVER_RAISED - unreachable)}"
    )


def test_the_listed_ones_are_still_exported():
    """An entry naming a class that no longer exists hides its replacement."""
    missing = sorted(name for name in NEVER_RAISED if name not in heldtospec.__all__)
    assert missing == [], missing


@pytest.mark.parametrize("name", sorted(NEVER_RAISED))
def test_a_listed_exception_is_at_least_constructible(name):
    """If it is going to sit in the public surface, it must not be broken:
    a caller who catches it should also be able to raise it themselves."""
    cls = getattr(heldtospec, name)
    with pytest.raises(cls):
        raise cls("probe")


def test_the_reachable_ones_are_the_documented_majority_case():
    """Recorded as a measurement so the ratio is visible when the decision is
    made: 14 of 37 when this was written, 15 of 37 once `OutputWriteError`
    earned its place."""
    source = _package_source()
    reachable = [n for n in _public_exceptions() if _is_reachable(n, source)]
    assert len(reachable) + len(NEVER_RAISED) == len(_public_exceptions())
    assert "HeldToSpecError" in reachable, "the base class must stay catchable"
