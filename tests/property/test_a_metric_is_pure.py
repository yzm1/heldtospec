"""Computing a metric twice on the same frame must give the same answer.

The sweeps beside this one vary the *input*: shuffle the rows, add a constant,
introduce nulls. None varies the *number of calls*. A metric that accumulates
into a module-level list, caches on a mutable default, or advances a generator
answers correctly the first time and differently afterwards -- and every
existing property here would pass, because each one calls the metric once per
frame it builds.

That failure mode is not hypothetical in this codebase. `--dist loadfile` is
mandatory for the suite precisely because the metric registry is process-global
state, and the caching decision recorded in `docs/ROADMAP.md` is about values
surviving between calls within one process.

Subjects come from the registry rather than a list, for the reason the row-order
sweep records: a hand-narrowed set "quietly dropped `column_kurtosis`", which
carried the same defect as `column_skewness`.

Nothing is excluded. A metric that reads outside its frame -- history, a
baseline, a clock -- would be a legitimate exception, and none of the metrics
that take a plain float column with no required parameters does so. If one is
added, this test should fail and the exception should be argued here rather
than assumed.
"""

import math

import polars as pl
import pytest

from heldtospec.capabilities import MetricInputMode
from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.registry import _REGISTRY

VALUES = [1.0, 2.0, 3.0, 4.0, 5.0]


def _accepts_a_clean_float_column() -> list[str]:
    """Metrics needing no configuration that answer for a plain float column."""
    discover_and_load_all_metrics()
    frame = pl.LazyFrame({"col": VALUES})

    accepted = []
    for name, meta in _REGISTRY.items():
        needs_config = any(
            spec.get("required", False) for spec in (meta.parameters or {}).values()
        )
        if needs_config or meta.input_mode is MetricInputMode.PREDICTOR_TARGET:
            continue
        try:
            result = meta.callable(frame)
        except Exception:
            continue
        if result.error is None:
            accepted.append(name)
    return sorted(accepted)


CANDIDATES = _accepts_a_clean_float_column()


def _same(first, second) -> bool:
    if isinstance(first, float) and isinstance(second, float):
        return first == second or (math.isnan(first) and math.isnan(second))
    return first == second


def test_the_sweep_has_metrics_to_run():
    """Guard: an empty list would make every case below pass vacuously."""
    assert len(CANDIDATES) >= 30, CANDIDATES


@pytest.mark.parametrize("name", CANDIDATES)
def test_the_same_frame_twice_gives_the_same_value(name: str):
    metric = _REGISTRY[name].callable

    first = metric(pl.LazyFrame({"col": VALUES}))
    second = metric(pl.LazyFrame({"col": VALUES}))

    assert _same(first.value, second.value), (
        f"'{name}' answered {first.value!r} then {second.value!r} for identical "
        "input. A metric that changes with the number of times it is called "
        "carries state between calls."
    )


@pytest.mark.parametrize("name", CANDIDATES)
def test_one_frame_object_called_twice_gives_the_same_value(name: str):
    """The stricter half: the *same* LazyFrame, not an equal one.

    A metric that mutates the frame it was handed -- appending a column,
    consuming a scan -- passes the case above, which builds a fresh frame each
    time, and fails here.
    """
    metric = _REGISTRY[name].callable
    frame = pl.LazyFrame({"col": VALUES})

    first = metric(frame)
    second = metric(frame)

    assert _same(first.value, second.value), (
        f"'{name}' answered {first.value!r} then {second.value!r} when handed "
        "the same frame object twice; it mutates its input."
    )
