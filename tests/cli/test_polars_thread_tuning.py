"""`--polars-threads` and the environment variable it writes.

Two defects, both invisible from the code alone:

1. `--polars-threads N` on a serial run did nothing and said nothing. Polars
   fixes its thread pool when it is imported and exposes no runtime setter
   (`pl.thread_pool_size()` is a getter), and `polars` is imported long before
   the CLI parses argv. The flag reaches only the workers a *parallel* run
   spawns, because those import polars afresh. Serially the branch that writes
   the variable is not even reached: `_create_parallel_executor` returns early.

2. In parallel mode HeldToSpec overwrote a `POLARS_MAX_THREADS` that was already
   in the environment. That value is an explicit choice by whoever launched
   the process, typically a container CPU limit, and
   `multiprocessing.cpu_count()` reports the host's CPUs rather than a cgroup
   quota -- so the auto-tuning replaced a deliberate cap with a number derived
   from hardware the process cannot actually use.
"""

from __future__ import annotations

import logging
import os
from argparse import Namespace

import pytest

from heldtospec.cli.main import _create_parallel_executor

_VAR = "POLARS_MAX_THREADS"


@pytest.fixture(autouse=True)
def _isolate_the_variable():
    """Save and restore the variable around every test in this file.

    `monkeypatch.delenv(_VAR, raising=False)` is not enough. The code under
    test writes `os.environ[_VAR]` itself, and monkeypatch can only undo what
    monkeypatch did -- deleting a variable that was never set records nothing
    to restore. So the value written by these tests escaped the file and
    stayed set for everything that ran afterwards in the same xdist worker.

    Nothing here has been shown to change a metric's result, but this is
    process-global state that Polars reads at import, so any later test that
    spawns a subprocess would inherit it. A test that alters the environment
    for its neighbours is a flake waiting for the right ordering.
    """
    sentinel = object()
    before = os.environ.get(_VAR, sentinel)
    os.environ.pop(_VAR, None)
    try:
        yield
    finally:
        os.environ.pop(_VAR, None)
        if before is not sentinel:
            os.environ[_VAR] = before


def _args(**overrides) -> Namespace:
    base = {"parallel": False, "workers": 1, "polars_threads": None}
    base.update(overrides)
    return Namespace(**base)


def test_serial_run_with_the_flag_warns_instead_of_doing_nothing(caplog, monkeypatch):
    with caplog.at_level(logging.WARNING, logger="heldtospec"):
        executor = _create_parallel_executor(_args(polars_threads=4), config=None)

    assert executor is None
    assert _VAR not in os.environ, (
        "a serial run must not write the variable; it cannot take effect"
    )
    warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert any("--polars-threads 4 had no effect" in m for m in warnings), warnings
    assert any(_VAR in m for m in warnings), (
        "the warning must name the variable to set instead, or it is not actionable"
    )


def test_a_serial_run_without_the_flag_stays_silent(caplog):
    with caplog.at_level(logging.WARNING, logger="heldtospec"):
        assert _create_parallel_executor(_args(), config=None) is None
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_an_existing_setting_survives_a_parallel_run(caplog, monkeypatch):
    monkeypatch.setenv(_VAR, "2")
    monkeypatch.setattr("multiprocessing.cpu_count", lambda: 64)

    executor = None
    try:
        with caplog.at_level(logging.INFO, logger="heldtospec"):
            executor = _create_parallel_executor(
                _args(parallel=True, workers=4), config=None
            )
    finally:
        if executor is not None:
            executor.shutdown(wait=False, cancel_futures=True)

    assert os.environ[_VAR] == "2", (
        "HeldToSpec overwrote a deliberate cap with a number derived from host CPUs"
    )
    assert any("already set" in r.getMessage() for r in caplog.records)


def test_auto_tuning_still_happens_when_nothing_is_set(caplog, monkeypatch):
    """The fix must not disable the tuning, only stop it clobbering a choice."""
    monkeypatch.setattr("multiprocessing.cpu_count", lambda: 64)

    executor = None
    try:
        with caplog.at_level(logging.INFO, logger="heldtospec"):
            executor = _create_parallel_executor(
                _args(parallel=True, workers=4), config=None
            )
    finally:
        if executor is not None:
            executor.shutdown(wait=False, cancel_futures=True)

    assert os.environ[_VAR] == "16", "64 CPUs over 4 workers is 16 threads each"


def test_the_explicit_flag_beats_an_environment_value(monkeypatch):
    monkeypatch.setenv(_VAR, "2")

    executor = None
    try:
        executor = _create_parallel_executor(
            _args(parallel=True, workers=4, polars_threads=6), config=None
        )
    finally:
        if executor is not None:
            executor.shutdown(wait=False, cancel_futures=True)

    assert os.environ[_VAR] == "6"


def test_polars_still_has_no_runtime_setter():
    """The premise of the warning, asserted rather than assumed.

    If a future Polars grows a way to resize the pool after import, the
    warning becomes wrong and `--polars-threads` should start working
    serially. This test is what notices.
    """
    import polars as pl

    setters = [
        name
        for name in dir(pl)
        if "thread" in name.lower() and name.startswith(("set_", "config_"))
    ]
    assert not setters, f"Polars now exposes {setters}; revisit the serial warning"
