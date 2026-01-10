"""Memory tracking utilities for benchmarks.

This module provides cross-platform memory reporting for benchmark output.
Uses tracemalloc for peak memory and psutil for process memory (if available).
"""

import sys
import tracemalloc
from dataclasses import dataclass
from typing import Any, Callable, TypeVar

T = TypeVar("T")


@dataclass
class MemoryStats:
    """Memory statistics from a benchmark run."""

    peak_memory_mb: float
    """Peak memory usage during execution (MB) via tracemalloc."""

    current_memory_mb: float | None
    """Current process memory (MB) via psutil, None if unavailable."""

    def __str__(self) -> str:
        parts = [f"peak={self.peak_memory_mb:.2f}MB"]
        if self.current_memory_mb is not None:
            parts.append(f"current={self.current_memory_mb:.2f}MB")
        return ", ".join(parts)

    def to_dict(self) -> dict[str, float | None]:
        return {
            "peak_memory_mb": self.peak_memory_mb,
            "current_memory_mb": self.current_memory_mb,
        }


def get_process_memory_mb() -> float | None:
    """Get current process memory usage in MB using psutil (if available)."""
    try:
        import psutil

        process = psutil.Process()
        return process.memory_info().rss / (1024 * 1024)
    except ImportError:
        return None
    except Exception:
        return None


def measure_memory(
    func: Callable[..., T], *args: Any, **kwargs: Any
) -> tuple[T, MemoryStats]:
    """
    Execute a function while measuring memory usage.

    Args:
        func: Function to execute
        *args: Positional arguments for func
        **kwargs: Keyword arguments for func

    Returns:
        Tuple of (function result, MemoryStats)

    Example:
        result, mem = measure_memory(expensive_function, arg1, arg2)
        print(f"Result: {result}, Memory: {mem}")
    """
    # Start tracemalloc for peak tracking
    tracemalloc.start()

    try:
        result = func(*args, **kwargs)
    finally:
        current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()

    peak_mb = peak / (1024 * 1024)
    current_mb = get_process_memory_mb()

    return result, MemoryStats(peak_memory_mb=peak_mb, current_memory_mb=current_mb)


class MemoryTracker:
    """
    Context manager for tracking memory usage.

    Example:
        with MemoryTracker() as tracker:
            # expensive operations
            df = pl.read_csv("large.csv")

        print(f"Peak memory: {tracker.stats.peak_memory_mb:.2f}MB")
    """

    def __init__(self) -> None:
        self.stats: MemoryStats | None = None

    def __enter__(self) -> "MemoryTracker":
        tracemalloc.start()
        return self

    def __exit__(self, *args: Any) -> None:
        current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        peak_mb = peak / (1024 * 1024)
        current_mb = get_process_memory_mb()

        self.stats = MemoryStats(peak_memory_mb=peak_mb, current_memory_mb=current_mb)


def format_memory_table_header() -> str:
    """Get a header line for memory columns in benchmark tables."""
    return "Peak Mem (MB)"


def format_memory_value(stats: MemoryStats | None) -> str:
    """Format memory stats for table output."""
    if stats is None:
        return "N/A"
    return f"{stats.peak_memory_mb:.2f}"


# Check for psutil availability
def check_psutil_available() -> bool:
    """Check if psutil is available for process memory tracking."""
    try:
        import psutil

        return True
    except ImportError:
        return False


if __name__ == "__main__":
    # Simple test
    import time

    def test_func() -> list[int]:
        # Allocate some memory
        data = list(range(1_000_000))
        time.sleep(0.1)
        return data

    result, mem = measure_memory(test_func)
    print(f"List length: {len(result)}")
    print(f"Memory: {mem}")
    print(f"psutil available: {check_psutil_available()}")
