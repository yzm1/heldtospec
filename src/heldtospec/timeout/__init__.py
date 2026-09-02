# src/heldtospec/timeout/__init__.py
"""Timeout support for long-running operations.

This module provides a TimeoutContext that can be used to enforce
time limits on operations. The context is passed to library functions;
the calling code (e.g., CLI) is responsible for creating and configuring it.

Example usage (library code):
    def process_data(
        df,
        timeout_ctx: TimeoutContext | None = None
    ):
        with timeout_ctx or NullTimeoutContext():
            # This block will raise TimeoutError if the timeout expires
            return expensive_computation(df)

Example usage (CLI code):
    timeout_ctx = TimeoutContext(seconds=30.0)
    try:
        result = process_data(df, timeout_ctx=timeout_ctx)
    except TimeoutError as e:
        print(f"Operation timed out: {e}")
"""

from heldtospec.timeout.context import (
    NullTimeoutContext,
    TimeoutContext,
    TimeoutExpiredError,
)

__all__ = ["TimeoutContext", "NullTimeoutContext", "TimeoutExpiredError"]
