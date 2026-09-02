"""Cleanup scopes must be per-thread.

`CleanupRegistry` kept a single global LIFO stack of scopes shared by every
thread. When two threads' scopes overlapped and closed out of order, each
popped the other's: thread A exiting cleaned thread B's resources while B was
still using them, and B's exit then cleaned A's.

    A exited. cleaned: ['B']     <- A destroyed B's resource
    B exited. cleaned: ['B','A']

The root scope stays global, because `register()` outside any scope plus atexit
and signal cleanup all depend on it; only the nested stack is thread-local.
"""

import threading
import time

import pytest

from heldtospec.resources import cleanup_registry


@pytest.fixture(autouse=True)
def _clean_registry():
    cleanup_registry._scopes = [{}]
    cleanup_registry._is_cleaning = False
    yield
    cleanup_registry._scopes = [{}]
    cleanup_registry._is_cleaning = False


def test_overlapping_scopes_clean_their_own_resources():
    """The failure ordering: A enters, B enters, A exits FIRST."""
    cleaned: list[str] = []
    entered_a = threading.Event()
    entered_b = threading.Event()

    def thread_a():
        with cleanup_registry.cleanup_scope():
            cleanup_registry.register("res-A", lambda: cleaned.append("A"))
            entered_a.set()
            entered_b.wait(timeout=5)

    def thread_b():
        entered_a.wait(timeout=5)
        with cleanup_registry.cleanup_scope():
            cleanup_registry.register("res-B", lambda: cleaned.append("B"))
            entered_b.set()
            time.sleep(0.2)  # stay open while A exits

    ta = threading.Thread(target=thread_a)
    tb = threading.Thread(target=thread_b)
    ta.start()
    tb.start()
    ta.join(timeout=5)
    tb.join(timeout=5)

    assert cleaned == ["A", "B"], (
        f"each thread must clean its own resource, got {cleaned}"
    )


def test_nested_scopes_on_one_thread_still_lifo():
    cleaned: list[str] = []
    with cleanup_registry.cleanup_scope():
        cleanup_registry.register("outer", lambda: cleaned.append("outer"))
        with cleanup_registry.cleanup_scope():
            cleanup_registry.register("inner", lambda: cleaned.append("inner"))
        assert cleaned == ["inner"], "inner scope must clean on its own exit"
    assert cleaned == ["inner", "outer"]


def test_scope_cleans_even_when_body_raises():
    cleaned: list[str] = []
    with pytest.raises(ValueError):
        with cleanup_registry.cleanup_scope():
            cleanup_registry.register("r", lambda: cleaned.append("r"))
            raise ValueError("boom")
    assert cleaned == ["r"]


def test_cleanup_all_reaches_other_threads_scopes():
    """atexit/signal cleanup must not miss resources owned by other threads."""
    cleaned: list[str] = []
    entered = threading.Event()
    release = threading.Event()

    def worker():
        with cleanup_registry.cleanup_scope():
            cleanup_registry.register("worker-res", lambda: cleaned.append("worker"))
            entered.set()
            release.wait(timeout=5)

    t = threading.Thread(target=worker)
    t.start()
    entered.wait(timeout=5)
    try:
        cleanup_registry.cleanup_all()
        assert "worker" in cleaned, (
            "global cleanup must reach a resource registered on another thread"
        )
    finally:
        release.set()
        t.join(timeout=5)


def test_registering_outside_any_scope_uses_the_root():
    cleaned: list[str] = []
    cleanup_registry.register("rooted", lambda: cleaned.append("rooted"))
    cleanup_registry.cleanup_all()
    assert cleaned == ["rooted"]
