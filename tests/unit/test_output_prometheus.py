from unittest.mock import MagicMock, patch

import polars as pl
import pytest

# We need to install prometheus_client or mock it if not present
# The implementation handles ImportError gracefully, but for testing we assume we can mock it
# or that we are in environment where we can install it.
# Since we updated pyproject.toml, it might not be installed in the environment yet unless we run pip install.
# We will mock it entirely for the unit test to rely on the logic.
from quivra.output.prometheus import PrometheusOutput


class MockValidationResult:
    def __init__(self, data):
        self.results = pl.DataFrame(data)


@pytest.fixture
def mock_prometheus():
    with (
        patch("quivra.output.prometheus.push_to_gateway") as mock_push,
        patch("quivra.output.prometheus.write_to_textfile") as mock_write,
        patch("quivra.output.prometheus.CollectorRegistry") as mock_registry,
        patch("quivra.output.prometheus.Gauge") as mock_gauge,
        patch("quivra.output.prometheus.PROMETHEUS_AVAILABLE", True),
    ):
        # Setup Gauge mock to return a gauge instance
        gauge_instance = MagicMock()
        mock_gauge.return_value = gauge_instance

        yield {
            "push": mock_push,
            "write": mock_write,
            "registry": mock_registry,
            "gauge": mock_gauge,
            "gauge_instance": gauge_instance,
        }


def test_prometheus_output_write_file(mock_prometheus):
    output = PrometheusOutput()

    data = {
        "source": ["src1", "src1"],
        "task": ["t1", "t1"],
        "metric": ["row_count", "null_count"],
        "column": [None, "col1"],
        "value": [100.0, 5.0],
        "passed": [True, False],
        "scope": ["table", "column"],
    }
    result = MockValidationResult(data)
    config = {"file_path": "/tmp/metrics.prom"}

    output.write(result, config)

    # Verify Gauge creation
    mock_prometheus["gauge"].assert_any_call(
        "quivra_check_value",
        "Value measured by the validation check",
        ["source", "task", "scope", "column", "metric"],
        registry=mock_prometheus["registry"].return_value,
    )

    # Verify labels and setting values
    # row 1
    mock_prometheus["gauge_instance"].labels.assert_any_call(
        source="src1", task="t1", scope="table", column="", metric="row_count"
    )
    mock_prometheus["gauge_instance"].labels.return_value.set.assert_any_call(100.0)
    mock_prometheus["gauge_instance"].labels.return_value.set.assert_any_call(
        1
    )  # Passed status

    # Verify write_to_textfile called
    mock_prometheus["write"].assert_called_once_with(
        "/tmp/metrics.prom", mock_prometheus["registry"].return_value
    )
    mock_prometheus["push"].assert_not_called()


def test_prometheus_output_push_gateway(mock_prometheus):
    output = PrometheusOutput()

    data = {
        "source": ["src1"],
        "task": ["t1"],
        "metric": ["row_count"],
        "value": [100.0],
        "passed": [True],
    }
    result = MockValidationResult(data)
    config = {
        "push_gateway": "http://pushgateway:9091",
        "job": "my_job",
        "grouping_key": {"env": "prod"},
    }

    output.write(result, config)

    mock_prometheus["push"].assert_called_once_with(
        "http://pushgateway:9091",
        job="my_job",
        registry=mock_prometheus["registry"].return_value,
        grouping_key={"env": "prod"},
    )
    mock_prometheus["write"].assert_not_called()


def test_prometheus_output_no_config(mock_prometheus):
    output = PrometheusOutput()
    result = MockValidationResult([])  # Empty DF

    output.write(result, {})  # No config

    mock_prometheus["push"].assert_not_called()
    mock_prometheus["write"].assert_not_called()

    # Data but no config
    result = MockValidationResult({"source": ["s1"]})
    output.write(result, {})
    mock_prometheus["push"].assert_not_called()
    mock_prometheus["write"].assert_not_called()
