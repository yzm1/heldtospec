# src/quivra/cancellation/__init__.py
"""Cancellation support for long-running operations.

This module provides a CancellationToken that can be used to gracefully
cancel operations. The token is passed to library functions; the calling
code (e.g., CLI) is responsible for triggering cancellation.

Example usage (library code):
    def process_data(df, cancel_token: CancellationToken | None = None):
        for chunk in df.iter_chunks():
            if cancel_token and cancel_token.is_cancelled:
                raise OperationCancelledError("Processing cancelled by user")
            process_chunk(chunk)

Example usage (CLI code):
    token = CancellationToken()
    signal.signal(signal.SIGINT, lambda *_: token.cancel())
    try:
        process_data(df, cancel_token=token)
    except OperationCancelledError:
        print("Operation was cancelled")
"""

from quivra.cancellation.token import CancellationToken, OperationCancelledError

__all__ = ["CancellationToken", "OperationCancelledError"]
