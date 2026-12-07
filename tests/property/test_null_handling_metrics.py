"""No metric that reads a float column may be broken by nulls in it.

The list here used to name eight metrics by hand -- 8 of the 49 that run
without configuration. Its sibling
`test_no_metric_returns_a_silent_nan` derives its subjects from the registry
instead, and records why that mattered: a hand-narrowed filter "quietly
dropped `column_kurtosis` ... kurtosis carried the identical silent-NaN defect
as `column_skewness`, and the narrower filter is the reason the sweep found
one and not the other".

The same reasoning applies to nulls, so the subjects come from the registry
now: every metric that accepts a clean float column must also accept one with
nulls in it. Thirty-six qualify today, against the eight named before, and all
thirty-six already pass -- including on an all-null column, a single value, a
single value beside a null, and an empty column. This is a guard for the
metric added next, not a fix for one that exists.

A metric that rejects both frames is simply not a float-column metric and is
excluded by construction: the subjects are chosen by what works on clean
floats, so the comparison is always like for like.
"""

import math

import polars as pl
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from heldtospec.capabilities import MetricInputMode
from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.registry import _REGISTRY
from tests.conftest import st_float_values

CLEAN = [1.0, 2.0, 3.0, 4.0, 5.0]


def _accepts_a_clean_float_column() -> list[str]:
    """Metrics that need no configuration and return a value for plain floats."""
    discover_and_load_all_metrics()
    frame = pl.LazyFrame({"col": CLEAN})

    def unconfigured(meta) -> bool:
        return not any(
            spec.get("required", False) for spec in (meta.parameters or {}).values()
        )

    accepted = []
    for name, meta in _REGISTRY.items():
        if (
            not unconfigured(meta)
            or meta.input_mode is MetricInputMode.PREDICTOR_TARGET
        ):
            continue
        try:
            result = meta.callable(frame)
        except Exception:
            continue
        if result.error is None:
            accepted.append(name)
    return sorted(accepted)


NUMERIC_METRICS = _accepts_a_clean_float_column()


def test_the_sweep_has_metrics_to_run():
    """Guard: an empty list would make every test below pass vacuously."""
    assert len(NUMERIC_METRICS) >= 30


def test_the_sweep_is_wider_than_the_list_it_replaced():
    """The eight names that used to be hardcoded are still among the subjects."""
    previously_hardcoded = {
        "column_null_percentage",
        "column_uniqueness_percentage",
        "column_mean",
        "column_stddev",
        "column_min",
        "column_max",
        "column_median",
        "column_sum",
    }
    assert previously_hardcoded <= set(NUMERIC_METRICS)


@pytest.mark.parametrize(
    ("label", "values"),
    [
        ("nulls among values", [1.0, None, 3.0, None, 5.0]),
        ("all null", [None, None, None]),
        ("one value", [7.0]),
        ("one value and a null", [7.0, None]),
        ("empty", []),
    ],
)
@pytest.mark.parametrize("metric_name", NUMERIC_METRICS)
def test_nulls_do_not_break_a_metric(metric_name, label, values):
    frame = pl.DataFrame({"col": values}, schema={"col": pl.Float64}).lazy()

    result = _REGISTRY[metric_name].callable(frame)

    value = result.value
    assert not (
        isinstance(value, float) and (math.isnan(value) or math.isinf(value))
    ), f"{metric_name} returned {value} for {label}"


@given(values=st.lists(st_float_values, min_size=0, max_size=200))
@settings(
    max_examples=50,
    # Each example runs every registered metric, about 250 ms under xdist:
    # the 200 ms default deadline failed it for speed, which is not the claim.
    deadline=None,
    suppress_health_check=[
        HealthCheck.function_scoped_fixture,
        HealthCheck.too_slow,
    ],
)
def test_generated_columns_produce_no_nan_and_no_crash(values):
    """The original property, widened -- and corrected while widening it.

    The eight hardcoded metrics are all defined for any input, so asserting
    `result.error is None` held for them. Over the full set it does not, and
    should not: `column_kurtosis` answers "Could not calculate kurtosis
    (insufficient data?)" for a two-element column, which is the right answer.
    Refusing to compute something undefined is not a failure.

    What must never happen is a NaN, an infinity or an exception, which is the
    property the parametrised test above checks and the one that matters --
    a NaN threshold comparison silently passes.
    """
    frame = pl.DataFrame({"col": values}, schema={"col": pl.Float64}).lazy()

    for metric_name in NUMERIC_METRICS:
        result = _REGISTRY[metric_name].callable(frame)
        value = result.value
        assert not (
            isinstance(value, float) and (math.isnan(value) or math.isinf(value))
        ), f"{metric_name} returned {value} for {values[:6]}"


@pytest.mark.parametrize("metric_name", NUMERIC_METRICS)
def test_row_order_does_not_change_an_aggregate(metric_name):
    """Shuffling rows must not move an aggregate's answer.

    A metric that reads the physical order when it should not is invisible in
    ordinary use: the data arrives sorted, the number looks plausible, and it
    changes when an upstream job reorders rows. `monotonic_check` is the one
    legitimate exception -- monotonicity *is* a property of order -- and it is
    asserted to differ rather than excluded, so the sweep cannot quietly stop
    testing anything.
    """
    ordered = [5.0, 1.0, 4.0, 2.0, 3.0, 9.0, 7.0, 6.0, 8.0, 0.0]
    shuffled = [3.0, 9.0, 0.0, 5.0, 7.0, 1.0, 8.0, 4.0, 6.0, 2.0]
    assert sorted(ordered) == sorted(shuffled) and ordered != shuffled

    def value(values):
        result = _REGISTRY[metric_name].callable(pl.LazyFrame({"col": values}))
        return None if result.error else result.value

    if metric_name == "monotonic_check":
        assert value(ordered) != value(shuffled), (
            "monotonic_check is order-sensitive by definition; if this stops "
            "being true the exception below is covering nothing"
        )
        return

    assert value(ordered) == value(shuffled)


#: The same values in each numeric type a real column plausibly arrives as.
#: Every sweep in this file used Float64 until now, so a metric that assumed
#: floats would have passed all of them while failing on an integer column --
#: and integer columns are at least as common in real data.
EQUIVALENT_DTYPES = {
    "Int64": pl.Int64,
    "Int32": pl.Int32,
    "Float32": pl.Float32,
}


@pytest.mark.parametrize("dtype_name", sorted(EQUIVALENT_DTYPES))
@pytest.mark.parametrize("metric_name", NUMERIC_METRICS)
def test_the_same_numbers_answer_the_same_in_any_numeric_dtype(metric_name, dtype_name):
    """1, 2, 3 is the same data whether it arrives as Int64 or Float64."""
    values = [1, 2, 3, 4, 5, 5, 7, 8, 9, 10]
    as_float = pl.LazyFrame(
        {"col": [float(v) for v in values]}, schema={"col": pl.Float64}
    )
    as_other = pl.LazyFrame(
        {"col": [float(v) for v in values]}
        if "Float" in dtype_name
        else {"col": values},
        schema={"col": EQUIVALENT_DTYPES[dtype_name]},
    )

    def answer(frame):
        result = _REGISTRY[metric_name].callable(frame)
        return ("error",) if result.error else ("value", result.value)

    expected, actual = answer(as_float), answer(as_other)
    assert expected[0] == actual[0], f"{metric_name}: {expected} vs {actual}"
    if expected[0] == "value" and isinstance(expected[1], (int, float)):
        assert math.isclose(float(expected[1]), float(actual[1]), rel_tol=1e-6), (
            f"{metric_name}: Float64={expected[1]} {dtype_name}={actual[1]}"
        )


def test_standard_deviation_survives_a_large_offset():
    """Adding a constant must not move the spread.

    A naive one-pass variance loses catastrophic precision here -- the classic
    numerical defect in this metric. Polars is exact to the last bit at an
    offset of 1e15, and this pins that rather than assuming it.
    """
    import statistics

    base = [1.0, 2.0, 3.0, 4.0, 5.0]
    expected = statistics.stdev(base)

    for offset in (0.0, 1e6, 1e9, 1e12, 1e15):
        shifted = [value + offset for value in base]
        result = _REGISTRY["column_stddev"].callable(pl.LazyFrame({"col": shifted}))

        assert result.error is None
        assert math.isclose(result.value, expected, rel_tol=1e-9), (
            f"offset {offset:g}: {result.value} != {expected}"
        )
