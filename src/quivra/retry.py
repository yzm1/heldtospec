import logging
import random
import time
from dataclasses import dataclass, field
from functools import wraps
from typing import Any, Callable, ParamSpec, TypeVar

from .errors import OperationCancelledError, TimeoutExpiredError
from .log import logger

#: Never retried, whatever retryable_exceptions says - these mean stop.
_NEVER_RETRY = (OperationCancelledError, TimeoutExpiredError)

P = ParamSpec("P")
T = TypeVar("T")


@dataclass
class RetryPolicy:
    """Configuration for retry logic."""

    max_attempts: int = 3
    initial_delay: float = 1.0
    max_delay: float = 60.0
    backoff_factor: float = 2.0
    jitter: bool = True
    retryable_exceptions: tuple[type[Exception], ...] = field(
        default_factory=lambda: (Exception,)
    )

    def should_retry(self, attempt: int, exception: Exception) -> bool:
        """Determines if a retry should be attempted."""
        if attempt >= self.max_attempts:
            return False
        if isinstance(exception, _NEVER_RETRY):
            # Cancellation and timeout mean "stop", so retrying them is
            # actively wrong: retryable_exceptions defaults to (Exception,),
            # which matched both. A cancelled operation slept through the
            # backoff and tried again, and an expired deadline responded by
            # waiting longer and extending the run past the limit it just blew.
            return False
        return isinstance(exception, self.retryable_exceptions)

    def get_delay(self, attempt: int) -> float:
        """Calculates the delay before the next attempt."""
        delay = min(
            self.initial_delay * (self.backoff_factor ** (attempt - 1)), self.max_delay
        )
        if self.jitter:
            delay = min(delay * (0.5 + random.random()), self.max_delay)
        return delay


def retry_with_policy(
    policy: RetryPolicy | None = None,
) -> Callable[[Callable[P, T]], Callable[P, T]]:
    """Decorator to retry a function call based on a RetryPolicy."""

    def decorator(func: Callable[P, T]) -> Callable[P, T]:
        @wraps(func)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
            nonlocal policy
            # If no policy provided at decoration time, check if one passed in kwargs?
            # Or just use default.
            # Ideally the policy might be passed as an argument to the function,
            # but decorators are usually static.
            # Let's support passing 'retry_policy' in kwargs if the function accepts it,
            # but that gets complicated.
            # For this simple implementation, we use the policy provided to the decorator.

            current_policy = policy or RetryPolicy()

            attempt = 1
            while True:
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    if not current_policy.should_retry(attempt, e):
                        logger.debug(
                            f"Retry stopped after {attempt} attempts or non-retryable exception: {e}"
                        )
                        raise

                    delay = current_policy.get_delay(attempt)
                    logger.warning(
                        f"Attempt {attempt}/{current_policy.max_attempts} failed for '{func.__name__}': {e}. "
                        f"Retrying in {delay:.2f}s..."
                    )
                    time.sleep(delay)
                    attempt += 1

        return wrapper

    return decorator


def execute_with_retry(
    func: Callable[[], T], policy: RetryPolicy, context_msg: str = "Operation"
) -> T:
    """Executes a callable with the given retry policy."""
    attempt = 1
    while True:
        try:
            return func()
        except Exception as e:
            if not policy.should_retry(attempt, e):
                if attempt > 1:
                    logger.error(f"{context_msg} failed after {attempt} attempts: {e}")
                raise

            delay = policy.get_delay(attempt)
            logger.warning(
                f"{context_msg} failed (attempt {attempt}/{policy.max_attempts}): {e}. "
                f"Retrying in {delay:.2f}s..."
            )
            time.sleep(delay)
            attempt += 1
