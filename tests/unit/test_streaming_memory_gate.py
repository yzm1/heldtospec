"""The scheduled streaming benchmark must enforce a real memory bound."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "benchmarks" / "bench_streaming.py"
SPEC = importlib.util.spec_from_file_location("bench_streaming", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
BENCHMARK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BENCHMARK)


def test_sublinear_memory_growth_passes_both_bounds():
    result = BENCHMARK.evaluate_memory_bound(
        lower_rows=1_000_000,
        upper_rows=8_000_000,
        lower_peak_mib=150,
        upper_peak_mib=220,
        max_growth_mib=128,
        max_rss_ratio=2,
    )

    assert result["passed"] is True
    assert result["row_ratio"] == 8
    assert result["rss_growth_mib"] == 70
    assert result["rss_ratio"] == pytest.approx(220 / 150)


@pytest.mark.parametrize(
    ("upper_peak", "max_growth", "max_ratio"),
    [
        (400, 200, 2.5),  # exceeds both bounds
        (250, 100, 3),  # exceeds only the absolute-growth bound
        (250, 200, 2),  # exceeds only the relative bound
    ],
)
def test_either_memory_regression_fails_the_gate(upper_peak, max_growth, max_ratio):
    result = BENCHMARK.evaluate_memory_bound(
        lower_rows=1_000_000,
        upper_rows=8_000_000,
        lower_peak_mib=100,
        upper_peak_mib=upper_peak,
        max_growth_mib=max_growth,
        max_rss_ratio=max_ratio,
    )

    assert result["passed"] is False


def test_row_sizes_must_actually_scale_up():
    with pytest.raises(ValueError, match="upper_rows"):
        BENCHMARK.evaluate_memory_bound(
            lower_rows=10,
            upper_rows=10,
            lower_peak_mib=100,
            upper_peak_mib=100,
            max_growth_mib=100,
            max_rss_ratio=2,
        )
