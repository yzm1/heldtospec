"""The focused sampling benchmark must not time invalid pipeline results."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from heldtospec.results import ExecutionStatus
from heldtospec.sampling import SamplingConfig

BENCHMARK_DIR = Path(__file__).resolve().parents[2] / "benchmarks"
sys.path.insert(0, str(BENCHMARK_DIR))
bench_sampling = importlib.import_module("bench_sampling")


class _MemoryTracker:
    stats = SimpleNamespace(peak_memory_mb=1.0)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None


def test_partial_pipeline_result_fails_the_benchmark(monkeypatch) -> None:
    executor = SimpleNamespace(
        execute=lambda *args, **kwargs: SimpleNamespace(
            status=ExecutionStatus.PARTIAL,
            tasks=[],
        )
    )
    monkeypatch.setattr(bench_sampling, "MemoryTracker", _MemoryTracker)

    with pytest.raises(RuntimeError, match="failed with status"):
        bench_sampling.run_benchmark_with_sampling(
            executor,
            object(),
            SamplingConfig(enabled=False),
            "invalid",
            100,
        )


def test_wrong_sample_size_fails_the_benchmark(monkeypatch) -> None:
    executor = SimpleNamespace(
        execute=lambda *args, **kwargs: SimpleNamespace(
            status=ExecutionStatus.SUCCESS,
            tasks=[SimpleNamespace(records=[{"metric": "row_count", "value": 99}])],
        )
    )
    monkeypatch.setattr(bench_sampling, "MemoryTracker", _MemoryTracker)

    with pytest.raises(RuntimeError, match=r"expected \[100\]"):
        bench_sampling.run_benchmark_with_sampling(
            executor,
            object(),
            SamplingConfig(enabled=False),
            "wrong rows",
            100,
        )
