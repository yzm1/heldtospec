import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from heldtospec.config.models import DegradationPolicy
from heldtospec.resilience import ResilientExecutor


def test_sequential_execution_success():
    policy = DegradationPolicy()
    executor = ResilientExecutor(policy)

    items = [1, 2, 3]
    results = list(executor.map(lambda x: x * 2, items))
    assert results == [2, 4, 6]
    assert executor.success_count == 3
    assert executor.failure_count == 0


def test_sequential_execution_failure_strict():
    policy = DegradationPolicy(continue_on_error=False)
    executor = ResilientExecutor(policy)

    def func(x):
        if x == 2:
            raise ValueError("Failure")
        return x

    items = [1, 2, 3]
    with pytest.raises(ValueError, match="Failure"):
        list(executor.map(func, items))

    assert executor.failure_count == 1
    # Items processed before failure might vary depending on generator,
    # but sequential stops at 2.


def test_sequential_execution_failure_continue():
    policy = DegradationPolicy(continue_on_error=True)
    executor = ResilientExecutor(policy)

    def func(x):
        if x == 2:
            raise ValueError("Failure")
        return x

    items = [1, 2, 3]
    results = list(executor.map(func, items))

    assert results == [1, 3]  # 2 is skipped/swallowed
    assert executor.success_count == 2
    assert executor.failure_count == 1


def test_max_failures_abort():
    policy = DegradationPolicy(continue_on_error=True, max_failures=1)
    executor = ResilientExecutor(policy)

    def func(x):
        raise ValueError("Fail")

    items = [1, 2, 3]
    with pytest.raises(RuntimeError, match="Max failures"):
        list(executor.map(func, items))

    assert (
        executor.failure_count == 2
    )  # 0 -> Fail (1 leq 1 ok), 1 -> Fail (2 > 1 abort)
    # Wait, check logic:
    # Fail 1: failure_count=1. 1 > 1 False. Continue.
    # Fail 2: failure_count=2. 2 > 1 True. Abort.


def test_max_failure_percentage_abort():
    policy = DegradationPolicy(
        continue_on_error=True, max_failure_percentage=0.2
    )  # 20%
    executor = ResilientExecutor(policy)

    # Total 10 items. Max 2 failures allowed (20%). 3rd failure should abort.
    items = range(10)

    def func(x):
        if x < 3:  # 0, 1, 2 fail
            raise ValueError("Fail")
        return x

    with pytest.raises(RuntimeError, match="Max failure percentage"):
        list(executor.map(func, items))

    # Check counts
    # 0 fail -> 1/10 = 10%. ok.
    # 1 fail -> 2/10 = 20%. ok (strictly greater? No, logic is > pct)
    # 2 fail -> 3/10 = 30%. Abort.
    assert executor.failure_count == 3


def test_record_result_manual():
    policy = DegradationPolicy(continue_on_error=True, max_failures=1)
    executor = ResilientExecutor(policy)
    executor.total_count = 5

    executor.record_result(True)
    assert executor.success_count == 1

    executor.record_result(False, "Fail 1")
    assert executor.failure_count == 1

    with pytest.raises(RuntimeError, match="Max failures"):
        executor.record_result(False, "Fail 2")


# --- map() must not carry stale counters between batches -------------------


def _maybe_fail(x):
    if x:
        raise ValueError("boom")
    return x


def test_map_resets_counters_between_batches():
    """map() reset total_count but not failure_count.

    Resetting the denominator while carrying the numerator over made the
    failure ratio meaningless: 5 failures recorded against a later 2-item batch
    evaluated as 250% and aborted a batch in which nothing had failed.
    """
    from heldtospec.config import DegradationPolicy
    from heldtospec.resilience import ResilientExecutor

    ex = ResilientExecutor(
        DegradationPolicy(continue_on_error=True, max_failure_percentage=0.6)
    )
    # 5 of 10 fail = 50%, under the limit.
    list(ex.map(_maybe_fail, [1] * 5 + [0] * 5))

    # A completely healthy batch must not inherit the previous failures.
    assert list(ex.map(_maybe_fail, [0, 0])) == [0, 0]
    assert ex.failure_count == 0
    assert ex.total_count == 2


def test_map_still_aborts_within_a_single_batch():
    """The reset must not disable the policy it is meant to keep honest."""
    from heldtospec.config import DegradationPolicy
    from heldtospec.resilience import ResilientExecutor

    ex = ResilientExecutor(
        DegradationPolicy(continue_on_error=True, max_failure_percentage=0.3)
    )
    with pytest.raises(RuntimeError, match="Max failure percentage"):
        list(ex.map(_maybe_fail, [1] * 5 + [0] * 5))


def test_max_failures_tolerates_exactly_that_many():
    """`max_failures=2` allows two failures and aborts on the third.

    _check_abort uses a strict `>`, so the threshold is "how many are
    tolerated", not "abort once this many occur".
    """
    from heldtospec.config import DegradationPolicy
    from heldtospec.resilience import ResilientExecutor

    ex = ResilientExecutor(DegradationPolicy(continue_on_error=True, max_failures=2))
    assert list(ex.map(_maybe_fail, [1, 1, 0])) == [0]

    ex2 = ResilientExecutor(DegradationPolicy(continue_on_error=True, max_failures=2))
    with pytest.raises(RuntimeError, match="Max failures"):
        list(ex2.map(_maybe_fail, [1, 1, 1, 0]))


def test_parallel_map_preserves_input_order():
    executor = ResilientExecutor(DegradationPolicy())

    def finish_in_reverse_order(value):
        time.sleep((2 - value) * 0.02)
        return value

    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(executor.map(finish_in_reverse_order, [0, 1, 2], pool))

    assert results == [0, 1, 2]
