import time
from unittest.mock import Mock, call

import pytest

from quivra.retry import RetryPolicy, execute_with_retry, retry_with_policy


def test_retry_policy_defaults():
    policy = RetryPolicy()
    assert policy.max_attempts == 3
    assert policy.initial_delay == 1.0
    assert policy.backoff_factor == 2.0
    assert policy.jitter
    assert policy.retryable_exceptions == (Exception,)


def test_execute_with_retry_success():
    func = Mock(return_value="success")
    policy = RetryPolicy()

    # execute_with_retry takes a 0-arg callable
    result = execute_with_retry(lambda: func("arg1", kw="kwarg1"), policy)

    assert result == "success"
    func.assert_called_once_with("arg1", kw="kwarg1")


def test_execute_with_retry_failure_then_success():
    # Setup: Fail twice, then succeed
    func = Mock(side_effect=[ValueError("fail1"), ValueError("fail2"), "success"])
    policy = RetryPolicy(max_attempts=3, initial_delay=0.01, backoff_factor=1.0)

    result = execute_with_retry(func, policy, "test")

    assert result == "success"
    assert func.call_count == 3


def test_execute_with_retry_max_attempts_exceeded():
    func = Mock(side_effect=ValueError("persistent failure"))
    policy = RetryPolicy(max_attempts=3, initial_delay=0.01)

    with pytest.raises(ValueError, match="persistent failure"):
        execute_with_retry(func, policy)

    assert func.call_count == 3


def test_execute_with_retry_non_retryable_exception():
    func = Mock(side_effect=KeyError("fatal error"))
    # Only retry ValueError
    policy = RetryPolicy(max_attempts=3, retryable_exceptions=(ValueError,))

    with pytest.raises(KeyError, match="fatal error"):
        execute_with_retry(func, policy)

    assert func.call_count == 1  # Should fail immediately


def test_retry_decorator():
    policy = RetryPolicy(max_attempts=2, initial_delay=0.01)

    @retry_with_policy(policy)
    def decorated_func(x):
        if x < 0:
            raise ValueError("negative")
        return x * 2

    # Success case
    assert decorated_func(10) == 20

    # Retry case (simulated with side_effect on a mock not easily doable on real function
    # without patching, so we trust execute_with_retry test covers the logic)
    # But we can test that it propagates the exception after retries
    with pytest.raises(ValueError):
        decorated_func(-1)


def test_exponential_backoff(monkeypatch):
    """Verify that sleep is called with increasing delays."""
    mock_sleep = Mock()
    monkeypatch.setattr(time, "sleep", mock_sleep)

    func = Mock(side_effect=[ValueError("1"), ValueError("2"), "success"])
    policy = RetryPolicy(
        max_attempts=3, initial_delay=10.0, backoff_factor=2.0, jitter=False
    )

    execute_with_retry(func, policy)

    assert mock_sleep.call_count == 2
    # First delay: 10.0
    # Second delay: 10.0 * 2.0 = 20.0
    mock_sleep.assert_has_calls([call(10.0), call(20.0)])
