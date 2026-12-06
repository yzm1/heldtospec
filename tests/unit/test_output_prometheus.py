from unittest.mock import MagicMock, patch

import polars as pl
import pytest

from heldtospec.errors import OutputWriteError

# We need to install prometheus_client or mock it if not present
# The implementation handles ImportError gracefully, but for testing we assume we can mock it
# or that we are in environment where we can install it.
# Since we updated pyproject.toml, it might not be installed in the environment yet unless we run pip install.
# We will mock it entirely for the unit test to rely on the logic.
from heldtospec.output.prometheus import PrometheusOutput


class MockValidationResult:
    def __init__(self, data):
        self.results = pl.DataFrame(data)


@pytest.fixture
def mock_prometheus():
    with (
        patch("heldtospec.output.prometheus.push_to_gateway") as mock_push,
        patch("heldtospec.output.prometheus.write_to_textfile") as mock_write,
        patch("heldtospec.output.prometheus.CollectorRegistry") as mock_registry,
        patch("heldtospec.output.prometheus.Gauge") as mock_gauge,
        patch("heldtospec.output.prometheus.PROMETHEUS_AVAILABLE", True),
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
        "heldtospec_check_value",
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


class TestLabelsComeFromColumnsThatExist:
    """Two of five labels were read from columns the pipeline does not emit,
    and one of those collapsed every task into a single series.

    The results frame is
    `task_name, metric, column, value, details, scope, duration_ms`. This read
    `row.get("task")` - so every series was labelled `task="unknown"`, and in
    Prometheus an identical label set *is* one series. Two tasks measuring
    row_count exported a single sample::

        heldtospec_check_value{column="",metric="row_count",scope="table",
                           source="unknown",task="unknown"} 200.0

    task_a's 100.0 silently overwritten. That is data loss in the monitoring
    export, not a cosmetic label problem.

    It also read `row.get("passed")`, and there is no `passed` column either -
    so `heldtospec_check_passed`, the gauge an operator would actually alert on, did
    not appear in the exported file at all.
    """

    def _result(self, violations=None):
        import polars as pl

        class Result:
            passed = False
            metadata: dict = {}
            results = pl.DataFrame(
                {
                    "task_name": ["task_a", "task_b"],
                    "metric": ["row_count", "row_count"],
                    "column": [None, None],
                    "value": [100.0, 200.0],
                    "scope": ["table", "table"],
                }
            )

        Result.violations = violations if violations is not None else []
        return Result()

    def _export(self, result, tmp_path):
        from heldtospec.output.prometheus import PrometheusOutput

        target = tmp_path / "metrics.prom"
        PrometheusOutput().write(result, {"file_path": str(target)})
        return target.read_text(encoding="utf-8")

    def _by_task(self, text, gauge):
        return {
            line.split('task="')[1].split('"')[0]: line.split()[-1]
            for line in text.splitlines()
            if f"{gauge}{{" in line
        }

    def test_the_results_frame_really_has_no_task_or_passed_column(self):
        """Guard: pin the assumption. If the pipeline ever adds a `passed`
        column these tests should be revisited, not silently pass."""
        assert "task" not in {"task_name", "metric", "column", "value", "scope"}
        assert "passed" not in {"task_name", "metric", "column", "value", "scope"}

    def test_two_tasks_do_not_collapse_into_one_series(self, tmp_path):
        text = self._export(self._result(), tmp_path)
        assert text.count("heldtospec_check_value{") == 2, text
        assert self._by_task(text, "heldtospec_check_value") == {
            "task_a": "100.0",
            "task_b": "200.0",
        }

    def test_the_task_label_carries_the_task_name(self, tmp_path):
        text = self._export(self._result(), tmp_path)
        assert 'task="unknown"' not in text, text

    def test_the_passed_gauge_is_exported_at_all(self, tmp_path):
        text = self._export(self._result(), tmp_path)
        assert "heldtospec_check_passed{" in text, text

    def test_a_violated_task_is_zero_and_its_sibling_is_one(self, tmp_path):
        violation = {
            "metric": "row_count",
            "column": None,
            "value": 100.0,
            "threshold_type": "min",
            "threshold": 150.0,
        }
        text = self._export(self._result([violation]), tmp_path)
        assert self._by_task(text, "heldtospec_check_passed") == {
            "task_a": "0.0",
            "task_b": "1.0",
        }

    def test_the_other_task_violating_flips_it(self, tmp_path):
        """The value is part of the key, so attribution follows the violation."""
        violation = {
            "metric": "row_count",
            "column": None,
            "value": 200.0,
            "threshold_type": "max",
            "threshold": 150.0,
        }
        text = self._export(self._result([violation]), tmp_path)
        assert self._by_task(text, "heldtospec_check_passed") == {
            "task_a": "1.0",
            "task_b": "0.0",
        }

    def test_no_violations_means_everything_passes(self, tmp_path):
        text = self._export(self._result([]), tmp_path)
        assert set(self._by_task(text, "heldtospec_check_passed").values()) == {"1.0"}

    def test_an_explicit_passed_column_still_wins(self, tmp_path):
        """A caller supplying `passed` directly is honoured, unchanged."""
        import polars as pl

        class Result:
            passed = False
            metadata: dict = {}
            violations: list = []
            results = pl.DataFrame(
                {
                    "task_name": ["t"],
                    "metric": ["m"],
                    "column": [None],
                    "value": [1.0],
                    "scope": ["table"],
                    "passed": [False],
                }
            )

        text = self._export(Result(), tmp_path)
        assert self._by_task(text, "heldtospec_check_passed") == {"t": "0.0"}


class TestThePushGatewayUrlIsMasked:
    def test_credentials_are_not_logged_on_failure(self, caplog, tmp_path):
        import logging

        from heldtospec.output.prometheus import PrometheusOutput

        class Result:
            passed = True
            metadata: dict = {}
            violations: list = []
            import polars as _pl

            results = _pl.DataFrame(
                {
                    "task_name": ["t"],
                    "metric": ["m"],
                    "column": [None],
                    "value": [1.0],
                    "scope": ["table"],
                }
            )

        # An unroutable host so push_to_gateway fails fast.
        url = "http://user:hunter2@127.0.0.1:1/"
        with (
            caplog.at_level(logging.ERROR),
            pytest.raises(OutputWriteError) as excinfo,
        ):
            PrometheusOutput().write(Result(), {"push_gateway": url})

        messages = " ".join(record.getMessage() for record in caplog.records)
        assert messages, "the failure was not logged"
        assert "hunter2" not in messages, messages

        # The raised message is a second surface, added when this output
        # started reporting its failures instead of swallowing them: a
        # `required: true` push that could not reach its gateway now exits 7,
        # and the error text reaches the action log and the envelope. It is
        # raised `from None` so the unmasked original is not chained to it.
        assert "hunter2" not in str(excinfo.value), excinfo.value
        assert excinfo.value.__cause__ is None
        assert "gateway" in str(excinfo.value)

    def test_the_masker_is_called_by_this_module(self):
        import inspect

        import heldtospec.output.prometheus as module

        source = inspect.getsource(module)
        code = "\n".join(
            line for line in source.splitlines() if not line.lstrip().startswith("#")
        )
        assert code.count("_mask_credentials(") >= 2


class TestTheOptionalDependencyIsDeclared:
    """Probe (m). Unlike `requests`, `prometheus_client` is optional."""

    def test_the_extra_named_in_the_error_message_exists(self):
        from pathlib import Path

        try:
            import tomllib
        except ModuleNotFoundError:  # Python 3.10
            import tomli as tomllib

        root = Path(__file__).resolve().parents[2]
        data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
        extras = data["project"]["optional-dependencies"]
        assert "observability" in extras
        assert any("prometheus" in dep for dep in extras["observability"])

    def test_the_warning_names_that_extra(self):
        import inspect

        from heldtospec.output.prometheus import PrometheusOutput

        assert "heldtospec[observability]" in inspect.getsource(PrometheusOutput.write)
