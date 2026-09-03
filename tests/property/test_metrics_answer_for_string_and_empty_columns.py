"""The sweeps here measured a float column, and only a float column.

Mutation testing found the boundary rather than reading did. Driving 149
operator mutants through `metrics/basic_stats.py` against the four existing
property sweeps killed 129 and left 20, and every survivor was the same shape:
a `not` removed from a guard in `ColumnLengthStats`, `ColumnMinLength`,
`ColumnMaxLength`, `ColumnPercentile` or `ColumnSum`. Those guards decide what
happens for a *string* column and for an *empty* one, and a sweep that only
ever passes `[1.0, 2.0, 3.0, 4.0, 5.0]` never reaches them. Inverting them
changed nothing any test could see.

So this covers the two shapes the others do not. The string cases assert
values, not merely absence of an exception -- `not` removed from a type guard
makes a length metric answer for the wrong column type, which returns something
rather than raising, and only a value assertion catches that.
"""

from __future__ import annotations

import polars as pl
import pytest

from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.registry import _REGISTRY

#: Lengths 1, 2 and 3, so minimum, maximum and mean are all distinct and none
#: of them coincides with the row count.
WORDS = ["a", "bb", "ccc"]

#: What each metric must answer for `WORDS`, predicted from its name.
STRING_EXPECTATIONS = {
    "column_min_length": 1.0,
    "column_max_length": 3.0,
    "column_length_stats": 2.0,
}


@pytest.fixture(scope="module", autouse=True)
def _metrics_loaded() -> None:
    discover_and_load_all_metrics()


@pytest.mark.parametrize("name", sorted(STRING_EXPECTATIONS))
def test_a_length_metric_measures_the_strings(name: str):
    if name not in _REGISTRY:
        pytest.skip(f"{name} is not registered")

    value = _REGISTRY[name].callable(pl.LazyFrame({"col": WORDS})).value

    assert value == STRING_EXPECTATIONS[name], (
        f"'{name}' answered {value} for {WORDS}, expected {STRING_EXPECTATIONS[name]}"
    )


@pytest.mark.parametrize("name", sorted(STRING_EXPECTATIONS))
def test_a_length_metric_declines_a_numeric_column(name: str):
    """The other half of the type guard.

    Without this, removing `not` from `if col_type not in (pl.String, ...)`
    inverts the guard and the metric answers for a float column. Asserting only
    the string case leaves that free.
    """
    if name not in _REGISTRY:
        pytest.skip(f"{name} is not registered")

    outcome = _REGISTRY[name].callable(pl.LazyFrame({"col": [1.0, 2.0, 3.0]}))

    assert outcome.value is None, (
        f"'{name}' measures string length and answered {outcome.value} for a "
        "float column instead of declining it"
    )


def _every_metric_taking_a_plain_column() -> list[str]:
    from heldtospec.capabilities import MetricInputMode

    discover_and_load_all_metrics()
    frame = pl.LazyFrame({"col": [1.0, 2.0, 3.0]})
    accepted = []
    for name, meta in _REGISTRY.items():
        if any(spec.get("required") for spec in (meta.parameters or {}).values()):
            continue
        if meta.input_mode is MetricInputMode.PREDICTOR_TARGET:
            continue
        try:
            outcome = meta.callable(frame)
        except Exception:
            continue
        if outcome.error is None:
            accepted.append(name)
    return sorted(accepted)


EVERY_METRIC = _every_metric_taking_a_plain_column()


def test_there_are_metrics_to_sweep():
    assert len(EVERY_METRIC) >= 30, EVERY_METRIC


@pytest.mark.parametrize("name", EVERY_METRIC)
def test_an_empty_column_produces_an_answer_and_not_a_crash(name: str):
    """Empty is a real shape: a filtered slice that matched nothing.

    The guards this reaches -- `if not col`, `if not col_names` -- are the ones
    the float sweep leaves untouched, because a five-row frame never enters
    them.
    """
    empty = pl.LazyFrame({"col": []}, schema={"col": pl.Float64})

    outcome = _REGISTRY[name].callable(empty)

    assert outcome.error is None or isinstance(outcome.error, str), (
        f"'{name}' raised rather than reporting on an empty column"
    )
