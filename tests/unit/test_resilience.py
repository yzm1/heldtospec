import concurrent.futures

import pytest

from quivra.config.models import DegradationPolicy
from quivra.resilience import ResilientExecutor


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
