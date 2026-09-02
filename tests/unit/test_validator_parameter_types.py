"""Metric parameter type checking against values as YAML actually spells them.

`validate_metric_parameters` compared with a bare `isinstance`, which gets two
things wrong for config-supplied values:

- YAML has no float literal distinct from int, so `ratio: 1` parses as `int`
  and `isinstance(1, float)` is False. Every round number written for a float
  parameter was rejected, and the user had to know to write `1.0`.
- `bool` subclasses `int`, so `isinstance(True, int)` is True and a YAML
  `true` was accepted as a number.
"""

import pytest

from heldtospec import registry
from heldtospec.errors import ConfigError
from heldtospec.metric_result import MetricResult
from heldtospec.validator import (
    validate_metric_capabilities,
    validate_metric_parameters,
)


@pytest.fixture(autouse=True)
def isolated_registry():
    saved = registry._REGISTRY.copy()
    yield
    registry._REGISTRY.clear()
    registry._REGISTRY.update(saved)


@pytest.fixture
def metric_with_params():
    @registry.register(
        description="probe",
        parameters={
            "ratio": {"type": float, "required": True, "description": "a float"},
            "count": {"type": int, "required": False, "default": 1, "description": "n"},
            "flag": {
                "type": bool,
                "required": False,
                "default": False,
                "description": "b",
            },
            "label": {
                "type": str,
                "required": False,
                "default": "",
                "description": "s",
            },
        },
    )
    def _probe(df, ratio, count=1, flag=False, label=""):
        return MetricResult(value=ratio)

    return "_probe"


class TestNumericTower:
    def test_int_is_accepted_for_a_float_parameter(self, metric_with_params):
        """`ratio: 1` in YAML must not be rejected for wanting `1.0`."""
        validate_metric_parameters(metric_with_params, {"ratio": 1})

    def test_float_is_still_accepted_for_a_float_parameter(self, metric_with_params):
        validate_metric_parameters(metric_with_params, {"ratio": 0.9})

    def test_float_is_rejected_for_an_int_parameter(self, metric_with_params):
        """The tower only runs one way - 0.5 rows is not an int."""
        with pytest.raises(ConfigError, match="expected type int"):
            validate_metric_parameters(metric_with_params, {"ratio": 1.0, "count": 0.5})

    def test_str_is_rejected_for_a_float_parameter(self, metric_with_params):
        with pytest.raises(ConfigError, match="expected type float"):
            validate_metric_parameters(metric_with_params, {"ratio": "0.9"})


class TestBoolIsNotANumber:
    @pytest.mark.parametrize("param", ["ratio", "count"])
    def test_bool_is_rejected_for_a_numeric_parameter(self, metric_with_params, param):
        """isinstance(True, int) is True; that must not make `true` a number."""
        params = {"ratio": 1.0}
        params[param] = True
        with pytest.raises(ConfigError, match="got bool"):
            validate_metric_parameters(metric_with_params, params)

    def test_bool_is_accepted_for_a_bool_parameter(self, metric_with_params):
        validate_metric_parameters(metric_with_params, {"ratio": 1.0, "flag": True})

    def test_int_is_rejected_for_a_bool_parameter(self, metric_with_params):
        with pytest.raises(ConfigError, match="expected type bool"):
            validate_metric_parameters(metric_with_params, {"ratio": 1.0, "flag": 1})


class TestOtherTypesUnaffected:
    def test_str_accepted(self, metric_with_params):
        validate_metric_parameters(metric_with_params, {"ratio": 1.0, "label": "x"})

    def test_int_rejected_for_str(self, metric_with_params):
        with pytest.raises(ConfigError, match="expected type str"):
            validate_metric_parameters(metric_with_params, {"ratio": 1.0, "label": 5})

    def test_missing_required_still_reported(self, metric_with_params):
        with pytest.raises(ConfigError, match="missing required parameter"):
            validate_metric_parameters(metric_with_params, {})

    def test_unknown_parameter_still_reported(self, metric_with_params):
        with pytest.raises(ConfigError, match="unknown parameters"):
            validate_metric_parameters(metric_with_params, {"ratio": 1.0, "nope": 1})


class TestUnknownMetricInCapabilityCheck:
    """`get_metric_metadata` raises for an unknown metric rather than
    returning None, so the `if not metadata: continue` guard was dead code and
    an unknown metric escaped from here as a ConfigError - pre-empting the
    dedicated existence check that reports it with a suggestion."""

    def test_unknown_metric_does_not_raise_from_the_capability_check(self):
        from heldtospec.config import AnalysisTask

        task = AnalysisTask(
            name="t",
            data_source_name="ds",
            scope="each_column",
            checks=["definitely_not_a_real_metric"],
        )
        # Must fall through quietly and leave reporting to the existence check.
        validate_metric_capabilities(task, set())
