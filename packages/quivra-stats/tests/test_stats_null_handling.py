"""An all-null column must not pass a drift gate.

`KSTest` guarded `len(data)` - the collected frame - while dropping nulls into
separate series it never measured. A column of three nulls has `len(data) == 3`,
so the guard passed, `scipy.stats.ks_2samp` received an empty array, and the
metric returned::

    MetricResult(value=nan, error=None)

That is a silent success, and it is worse than an error: every comparison
against NaN is False, so `nan > rule.max` and `nan < rule.min` both report "no
violation" and the run exits 0. A column that is 100% null - the worst state
data can be in - passed a drift check in either direction.

`PopulationStabilityIndex`, in the same module, already checked the
post-`drop_nulls` lengths. These tests pin both siblings so they cannot drift
apart again.
"""

import math

import polars as pl
import pytest
from quivra_stats.metrics import KSTest, PopulationStabilityIndex

ALL_NULL = pl.LazyFrame(
    {"act": [None, None, None], "exp": [1.0, 2.0, 3.0]},
    schema={"act": pl.Float64, "exp": pl.Float64},
)


@pytest.mark.parametrize("metric", [KSTest(), PopulationStabilityIndex()])
def test_all_null_column_is_an_error_not_a_nan(metric):
    """Both siblings must refuse, and neither may return NaN as a value."""
    result = metric(ALL_NULL, actual="act", expected="exp")

    assert result.error is not None, (
        f"{type(metric).__name__} reported success on an all-null column"
    )
    assert result.value is None
    assert not (isinstance(result.value, float) and math.isnan(result.value))


@pytest.mark.parametrize("metric", [KSTest(), PopulationStabilityIndex()])
def test_both_sides_null_is_an_error(metric):
    frame = pl.LazyFrame(
        {"act": [None, None], "exp": [None, None]},
        schema={"act": pl.Float64, "exp": pl.Float64},
    )
    result = metric(frame, actual="act", expected="exp")
    assert result.error is not None
    assert result.value is None


def test_ks_error_names_both_columns_and_their_counts():
    """The message has to say which side was empty; "Empty DF" did not."""
    result = KSTest()(ALL_NULL, actual="act", expected="exp")
    assert "act" in result.error and "exp" in result.error


def test_ks_still_works_on_ordinary_data():
    """Guard against over-fixing: real columns must still produce a statistic."""
    frame = pl.LazyFrame(
        {"act": [1.0, 2.0, 3.0, 4.0], "exp": [1.0, 2.0, 3.0, 4.0]},
    )
    result = KSTest()(frame, actual="act", expected="exp")
    assert result.error is None
    assert result.value == pytest.approx(0.0)


def test_ks_tolerates_some_nulls_without_refusing():
    """Only a *fully* empty side is an error; partial nulls are ordinary."""
    frame = pl.LazyFrame(
        {"act": [1.0, None, 3.0, 4.0], "exp": [1.0, 2.0, None, 4.0]},
    )
    result = KSTest()(frame, actual="act", expected="exp")
    assert result.error is None
    assert result.value is not None and not math.isnan(result.value)
