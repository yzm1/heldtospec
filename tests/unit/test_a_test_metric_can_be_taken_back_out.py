"""Three ways `heldtospec.testing`'s registry helpers left state behind.

These helpers mutate a process-global registry, which is the one kind of test
helper whose bugs travel: a metric left registered by one test is visible to
every test after it, in a suite the author of this package will never see.

Forty-six tests already covered this package and passed. None of them caught
these, and the reason is worth naming for each.

**`TestMetricBuilder.register()` threw away the undo callable.**
`register_test_metric` returns one -- its docstring records that being added,
because a test metric used to outlive its test. The builder called it and
discarded the result, returning `None`, so a metric registered through the
builder could not be removed: no handle existed. The existing builder tests
call `.build()` and check the function it produces, which never registers
anything, so the leak was outside what they looked at.

**The builder was order-dependent.** `with_error` cleared the value but
`returns_value` did not clear the error, so
`.with_error("boom").returns_value(5)` produced a `MetricResult` carrying
both -- a result no real metric returns -- while the same two calls in the
other order produced only the error. Each existing test set one of the two
and stopped, which is exactly the shape that cannot see an interaction.

**`unregister_test_metric` deleted anything you named.** It checked only
whether the name was in the registry, so `unregister_test_metric("row_count")`
-- a plausible typo, or a copy-paste from another test -- removed a built-in
for the rest of the process, and every run afterwards reported that metric as
not found. The existing test registers a fresh name and unregisters it, so
the guard's absence never showed.
"""

from __future__ import annotations

import polars as pl
import pytest

from heldtospec.metric_result import MetricResult
from heldtospec.testing import (
    TestMetricBuilder,
    register_test_metric,
    unregister_test_metric,
)


@pytest.fixture
def registry():
    from heldtospec.metric_loader import discover_and_load_all_metrics
    from heldtospec.registry import _REGISTRY

    discover_and_load_all_metrics()
    return _REGISTRY


@pytest.fixture(autouse=True)
def _no_leaks(registry):
    """Every test here must leave the registry as it found it -- including
    the tests about leaking."""
    before = dict(registry)
    yield
    leaked = set(registry) - set(before)
    removed = set(before) - set(registry)
    registry.clear()
    registry.update(before)
    assert not leaked, f"left behind: {leaked}"
    assert not removed, f"deleted: {removed}"


class TestTakingABuilderMetricBackOut:
    def test_register_hands_back_something_to_call(self, registry):
        undo = TestMetricBuilder("probe_builder").returns_value(1.0).register()

        assert callable(undo)
        assert "probe_builder" in registry

        undo()

        assert "probe_builder" not in registry

    def test_a_builder_metric_is_actually_callable_from_the_registry(self, registry):
        """Non-vacuity: registering the name is not the same as registering
        something that works, and an undo that removes a broken entry would
        satisfy the test above."""
        undo = TestMetricBuilder("probe_works").returns_value(7.0).register()
        try:
            result = registry["probe_works"].callable(pl.LazyFrame({"a": [1]}))

            assert result.value == 7.0
        finally:
            undo()


class TestTheBuilderReadsTheSameEitherWayRound:
    FRAME = pl.LazyFrame({"a": [1]})

    def _result(self, builder: TestMetricBuilder) -> MetricResult:
        return builder.build()(self.FRAME)

    def test_a_value_set_after_an_error_clears_the_error(self):
        """The interaction the old asymmetry allowed: a result with both a
        value and an error, which no metric can return and which
        `is_error_record` and `assert_metric_result` disagree about."""
        result = self._result(
            TestMetricBuilder("b").with_error("boom").returns_value(5.0)
        )

        assert result.value == 5.0
        assert result.error is None

    def test_an_error_set_after_a_value_clears_the_value(self):
        """The direction that already worked, asserted so the symmetry is
        the property rather than a side effect."""
        result = self._result(
            TestMetricBuilder("b").returns_value(5.0).with_error("boom")
        )

        assert result.value is None
        assert result.error == "boom"

    def test_details_survive_either_setter(self):
        """Details are orthogonal to the value/error pair, so clearing one of
        those must not clear these."""
        result = self._result(
            TestMetricBuilder("b").with_details({"n": 1}).returns_value(2.0)
        )

        assert result.details == {"n": 1}
        assert result.value == 2.0


class TestUnregisteringOnlyWhatWasRegistered:
    def test_a_metric_this_module_registered_can_be_removed(self, registry):
        register_test_metric("probe_unreg", lambda df: MetricResult(value=1.0))

        unregister_test_metric("probe_unreg")

        assert "probe_unreg" not in registry

    def test_a_builtin_is_refused_rather_than_deleted(self, registry):
        """The typo this guard exists for. Before it, the built-in was gone
        for the rest of the process and the failure surfaced somewhere
        else entirely, as 'Metric not found'."""
        with pytest.raises(ValueError) as raised:
            unregister_test_metric("row_count")

        assert "row_count" in str(raised.value)
        assert "row_count" in registry

    def test_a_name_that_exists_nowhere_is_refused_too(self):
        with pytest.raises(ValueError):
            unregister_test_metric("no_such_metric_anywhere")

    def test_unregistering_a_shadow_puts_the_builtin_back(self, registry):
        """Registering over a built-in and then unregistering must leave the
        built-in, not a hole. Removing the name would be the same defect one
        step later."""
        original = registry["row_count"]
        register_test_metric("row_count", lambda df: MetricResult(value=1.0))
        assert registry["row_count"] is not original

        unregister_test_metric("row_count")

        assert registry["row_count"] is original

    def test_the_undo_callable_also_stops_tracking_the_name(self, registry):
        """The two removal routes share one ledger. If `undo()` left the name
        recorded, a later `unregister_test_metric` for it would be accepted
        and would delete whatever had since taken the name."""
        undo = register_test_metric("probe_double", lambda df: MetricResult(value=1.0))
        undo()

        with pytest.raises(ValueError):
            unregister_test_metric("probe_double")
