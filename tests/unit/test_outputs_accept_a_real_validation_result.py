"""Every file-writing output must work against a real `ValidationResult`.

Four output test modules each define their own `MockValidationResult` -
`test_output_http.py`, `test_output_junit.py`, `test_output_slack.py` and
`test_output_prometheus.py` - and they are not the same class. The prometheus
one carries a single attribute (`results`) where the real `ValidationResult`
has eleven. Nothing checks any of them against the real thing, so all four can
drift from the contract independently and keep passing.

That is not hypothetical for this codebase: the plugin scaffold shipped code
reading `result.metrics` and `result.summary`, neither of which exists, and the
`hasattr` guards around them meant `include_details: true` silently sent almost
nothing. A stand-in that accepts any shape cannot catch that; a real
`ValidationResult` can.

These tests deliberately use no mock for the result. Outputs needing a network
endpoint or credentials are named and skipped rather than quietly omitted, so
the coverage gap stays visible.
"""

import polars as pl
import pytest

import quivra.output  # noqa: F401 - registers the built-in outputs
from quivra.api import ValidationResult
from quivra.output.registry import output_registry

# Outputs that cannot run without a remote endpoint or credentials. Named so the
# gap is explicit; everything else must accept a real result.
NEEDS_REMOTE = {"email", "s3", "slack", "teams", "webhook"}


@pytest.fixture
def real_result() -> ValidationResult:
    """No mock: the point is the actual dataclass every consumer receives."""
    return ValidationResult(
        passed=False,
        results=pl.DataFrame(
            {
                "task_name": ["t", "t"],
                "metric": ["row_count", "null_pct"],
                "column": [None, "c"],
                "value": [10.0, 0.5],
            }
        ),
        violations=[
            {
                "metric": "null_pct",
                "column": "c",
                "value": 0.5,
                "threshold_type": "max",
                "threshold": 0.1,
            }
        ],
        exit_code=1,
    )


def _local_outputs() -> list[str]:
    return sorted(set(output_registry.list_available()) - NEEDS_REMOTE)


def test_the_remote_only_list_is_still_accurate():
    """If an output stops needing credentials it should join the sweep below,
    rather than staying excluded because the list was never revisited."""
    available = set(output_registry.list_available())
    stale = sorted(NEEDS_REMOTE - available)
    assert not stale, f"NEEDS_REMOTE names outputs that no longer exist: {stale}"
    assert _local_outputs(), "no locally testable outputs found"


@pytest.mark.parametrize("name", _local_outputs())
def test_output_accepts_a_real_validation_result(name, real_result, tmp_path):
    """The plugin must read only attributes the real dataclass actually has."""
    config: dict[str, object] = {}
    if name == "prometheus":
        pytest.importorskip("prometheus_client")
        config = {"file_path": str(tmp_path / f"{name}.prom")}
    elif name != "stdout":
        config = {"path": str(tmp_path / f"out.{name}")}

    output_registry.get(name)().write(real_result, config)


@pytest.mark.parametrize("name", ["json", "csv", "junit", "parquet"])
def test_file_outputs_actually_write_something(name, real_result, tmp_path):
    """Accepting the result is not enough - a silent no-op would pass the test
    above, and `include_details` writing an empty section is exactly the defect
    the scaffold had."""
    target = tmp_path / f"out.{name}"
    output_registry.get(name)().write(real_result, {"path": str(target)})
    assert target.is_file(), f"{name} wrote no file"
    assert target.stat().st_size > 0, f"{name} wrote an empty file"


def test_prometheus_writes_the_violation_it_was_given(real_result, tmp_path):
    """A spot check that content reflects the input, not just that bytes landed."""
    pytest.importorskip("prometheus_client")
    target = tmp_path / "metrics.prom"
    output_registry.get("prometheus")().write(real_result, {"file_path": str(target)})
    text = target.read_text(encoding="utf-8")
    assert "quivra_check_value" in text
    assert 'metric="null_pct"' in text
