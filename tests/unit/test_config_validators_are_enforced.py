"""`validators:` was accepted by the config and evaluated by nothing.

`AnalysisTask.validators` and `.column_validators` are declared in the schema,
documented with a YAML example, backed by a registry, five built-in validators,
a `create_validator()` factory and a `validate_results()` driver - and a grep
for `column_validators` over `src/` returned only the model definition. So a
config whose quality gate was expressed as a validator was parsed, accepted and
never applied:

    columns:  {amount: [column_null_percentage]}        # value 25.0
    validators:
      column_null_percentage: {type: max, params: {max_value: 0}}

    $ heldtospec -c v1.yaml   ->  exit 0

The field's own description promises "Validators override thresholds if both are
specified for the same metric", which also could not happen.
"""

import polars as pl
import pytest

from heldtospec.cli import run_pipeline
from heldtospec.config import AnalysisTask, DataSourceDefinition, FileSource, RootConfig
from heldtospec.config.models import ThresholdRule, ValidatorConfig
from heldtospec.errors import ExitCode
from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.validation.thresholds import ThresholdViolation, apply_validators

METRIC = "column_null_percentage"


def _results(value=25.0, column="amount"):
    return [
        {"metric": METRIC, "value": value, "column": column, "scope": "each_column"}
    ]


def _validator(kind="max", **params):
    return ValidatorConfig(type=kind, params=params)


class TestAValidatorOnlyGateIsEnforced:
    def test_a_failing_validator_produces_a_violation(self):
        out = apply_validators(_results(), {METRIC: _validator(max_value=0)}, None, [])
        assert len(out) == 1
        assert out[0].metric == METRIC
        assert out[0].value == 25.0

    def test_a_passing_validator_produces_none(self):
        """The risk of the fix is failing runs that were fine."""
        assert (
            apply_validators(_results(), {METRIC: _validator(max_value=90)}, None, [])
            == []
        )

    def test_no_validators_returns_the_thresholds_untouched(self):
        existing = [ThresholdViolation(METRIC, "amount", 25.0, "max", 0.0)]
        assert apply_validators(_results(), None, None, existing) is existing

    def test_a_column_validator_is_applied(self):
        out = apply_validators(
            _results(), None, {"amount": {METRIC: _validator(max_value=0)}}, []
        )
        assert len(out) == 1

    def test_a_column_validator_does_not_leak_to_other_columns(self):
        out = apply_validators(
            _results(column="other"),
            None,
            {"amount": {METRIC: _validator(max_value=0)}},
            [],
        )
        assert out == []


class TestValidatorsOverrideThresholds:
    """The documented precedence, which nothing implemented."""

    def test_a_failing_validator_beats_a_passing_threshold(self):
        # `max: 50` passes at 25.0; the validator's `max_value: 0` does not.
        passing_threshold: list[ThresholdViolation] = []
        out = apply_validators(
            _results(), {METRIC: _validator(max_value=0)}, None, passing_threshold
        )
        assert len(out) == 1
        assert out[0].threshold == 0.0

    def test_a_passing_validator_discards_a_failing_threshold(self):
        failing_threshold = [ThresholdViolation(METRIC, "amount", 25.0, "max", 0.0)]
        out = apply_validators(
            _results(), {METRIC: _validator(max_value=90)}, None, failing_threshold
        )
        assert out == [], "the validator passed, so its verdict should win"

    def test_an_unrelated_threshold_violation_survives(self):
        other = [ThresholdViolation("row_count", None, 1.0, "min", 10.0)]
        out = apply_validators(
            _results(), {METRIC: _validator(max_value=90)}, None, other
        )
        assert out == other


class TestTheViolationShapeEveryRendererReads:
    """`cli/errors.py` renders `"↑ exceeds" if threshold_type == "max" else
    "↓ below"`, so a new threshold_type would print an exceeded maximum as
    "below"."""

    def test_a_max_validator_reports_threshold_type_max(self):
        out = apply_validators(_results(), {METRIC: _validator(max_value=0)}, None, [])
        assert out[0].threshold_type == "max"
        assert out[0].threshold == 0.0

    def test_a_min_validator_reports_threshold_type_min(self):
        out = apply_validators(
            _results(value=2.0), {METRIC: _validator("min", min_value=10)}, None, []
        )
        assert out[0].threshold_type == "min"
        assert out[0].threshold == 10.0

    def test_a_range_validator_reports_the_bound_that_was_passed(self):
        high = apply_validators(
            _results(value=500.0),
            {METRIC: _validator("range", min_value=0, max_value=100)},
            None,
            [],
        )
        assert (high[0].threshold_type, high[0].threshold) == ("max", 100.0)
        low = apply_validators(
            _results(value=-5.0),
            {METRIC: _validator("range", min_value=0, max_value=100)},
            None,
            [],
        )
        assert (low[0].threshold_type, low[0].threshold) == ("min", 0.0)

    def test_the_reason_survives_on_the_violation(self):
        out = apply_validators(_results(), {METRIC: _validator(max_value=0)}, None, [])
        assert out[0].message, "the validator's own explanation was dropped"

    def test_the_message_field_defaults_so_old_constructors_still_work(self):
        v = ThresholdViolation("m", None, 1.0, "max", 0.0)
        assert v.message is None


class TestANonNumericValueIsNotSilentlyPassed:
    def test_it_warns_rather_than_passing(self, caplog):
        rows = [{"metric": METRIC, "value": "n/a", "column": "amount"}]
        with caplog.at_level("WARNING"):
            out = apply_validators(rows, {METRIC: _validator(max_value=0)}, None, [])
        assert out == []
        assert "was not evaluated" in caplog.text


class TestAnUnknownValidatorTypeIsReportedAtConfigTime:
    def test_it_fails_and_lists_what_is_available(self):
        from pydantic import ValidationError

        with pytest.raises(ValidationError, match="unknown type") as exc_info:
            AnalysisTask(
                name="t",
                dataset="ds",
                scope="each_column",
                columns={"amount": [METRIC]},
                validators={METRIC: ValidatorConfig(type="no_such_validator")},
            )
        assert "max" in str(exc_info.value)

    def test_a_known_type_is_silent(self, caplog):
        with caplog.at_level("WARNING"):
            AnalysisTask(
                name="t",
                dataset="ds",
                scope="each_column",
                columns={"amount": [METRIC]},
                validators={METRIC: _validator(max_value=0)},
            )
        assert "unknown type" not in caplog.text


class TestTheDocumentedTemplateRuns:
    """The module docstring is the copy-paste template for a custom validator,
    and it called `ValidationOutcome.skip` - which does not exist."""

    def test_the_module_docstring_example_executes(self):
        import textwrap

        import heldtospec.validation.validators as module

        # Slice from the *start of the line* so dedent has a common prefix to
        # strip; slicing at the "@" leaves line one unindented and dedent no-ops.
        lines = (module.__doc__ or "").splitlines()
        first = next(
            i
            for i, line in enumerate(lines)
            if line.lstrip().startswith("@register_validator")
        )
        example = textwrap.dedent("\n".join(lines[first:]))
        namespace = {
            "register_validator": module.register_validator,
            "ValidationOutcome": module.ValidationOutcome,
            "Any": __import__("typing").Any,
        }
        exec(example, namespace)  # noqa: S102 - the point is that it runs
        cls = namespace["WithinPercentageValidator"]
        v = cls(baseline=100, tolerance_pct=5)
        assert v.validate("m", None, {}).status.value == "skipped"
        assert v.validate("m", 104, {}).status.value == "passed"
        assert v.validate("m", 200, {}).status.value == "failed"

    def test_the_dead_module_level_registry_is_gone(self):
        import heldtospec.validation.validators as module

        assert not hasattr(module, "_VALIDATOR_REGISTRY")

    def test_register_no_longer_promises_a_raise_it_never_performs(self):
        from heldtospec.validation.validators import ValidatorRegistry

        lines = (ValidatorRegistry.register.__doc__ or "").splitlines()
        assert not any(line.strip().startswith("Raises:") for line in lines), (
            "the docstring still declares a Raises section it does not honour"
        )
        assert "replaces" in " ".join(lines)


class TestEndToEnd:
    @pytest.fixture
    def csv(self, tmp_path):
        discover_and_load_all_metrics()
        path = tmp_path / "d.csv"
        pl.DataFrame(
            {"id": [1, 2, 3, 4], "amount": [10.0, 20.0, None, 40.0]}
        ).write_csv(path)
        return path

    def _cfg(self, csv, *, validators=None, thresholds=None):
        task = AnalysisTask(
            name="t", dataset="ds", scope="each_column", columns={"amount": [METRIC]}
        )
        if validators:
            task.validators = validators
        if thresholds:
            task.column_thresholds = {"amount": thresholds}
        return RootConfig(
            data_sources=[
                DataSourceDefinition(
                    name="ds", files=[FileSource(alias="main", path=str(csv))]
                )
            ],
            analysis_tasks=[task],
        )

    def test_a_validator_only_gate_fails_the_run(self, csv):
        frame, code, violations = run_pipeline(
            self._cfg(csv, validators={METRIC: _validator(max_value=0)})
        )
        assert code == ExitCode.THRESHOLD_VIOLATION
        assert len(violations) == 1
        assert "DATASOURCE_ERROR" not in frame["metric"].to_list()
        assert "TASK_EXECUTION_ERROR" not in frame["metric"].to_list()

    def test_a_validator_beats_a_passing_threshold_end_to_end(self, csv):
        _, code, violations = run_pipeline(
            self._cfg(
                csv,
                validators={METRIC: _validator(max_value=0)},
                thresholds={METRIC: ThresholdRule(max=50)},
            )
        )
        assert code == ExitCode.THRESHOLD_VIOLATION
        assert len(violations) == 1, "the threshold and validator both reported"

    def test_a_passing_validator_leaves_the_run_green(self, csv):
        _, code, violations = run_pipeline(
            self._cfg(csv, validators={METRIC: _validator(max_value=90)})
        )
        assert code == ExitCode.SUCCESS
        assert violations == []


class TestBooleanMetricsGateOnBothPaths:
    """`thresholds._coerce_numeric_value` maps a boolean to 1.0/0.0 and its
    comment says why: "`volume_anomaly` could detect the anomaly, return True,
    and the run still exited 0." That was finding 200, fixed for thresholds
    only - `builtin_validators._coerce_numeric` still returned None, so the
    validator came back *skipped*. Reachable now that validators are applied.
    """

    def test_a_true_value_fails_a_max_of_zero(self):
        from heldtospec.validation.builtin_validators import MaxValidator

        outcome = MaxValidator(max_value=0).validate("volume_anomaly", True, {})
        assert outcome.status.value == "failed"

    def test_a_false_value_passes_a_max_of_zero(self):
        from heldtospec.validation.builtin_validators import MaxValidator

        outcome = MaxValidator(max_value=0).validate("volume_anomaly", False, {})
        assert outcome.status.value == "passed"

    def test_the_two_gate_paths_agree_about_booleans(self):
        from heldtospec.validation.builtin_validators import _coerce_numeric
        from heldtospec.validation.thresholds import _coerce_numeric_value

        for value in (True, False):
            assert _coerce_numeric(value) == _coerce_numeric_value(value)

    def test_a_boolean_metric_produces_a_violation_end_to_end(self):
        out = apply_validators(
            [{"metric": "volume_anomaly", "value": True, "column": None}],
            {"volume_anomaly": _validator(max_value=0)},
            None,
            [],
        )
        assert len(out) == 1


class TestADegenerateBoundIsRefused:
    """`EqualsValidator` refused a non-finite tolerance (finding 349); the same
    mistake in a bound went unchecked. NaN is the dangerous one - every
    comparison against it is False, so the gate can never pass:

        MinValidator(min_value=nan) -> outcomes for 0/1/50/1e9: ['failed']
    """

    @pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
    def test_a_non_finite_min_is_refused(self, bad):
        from heldtospec.validation.builtin_validators import MinValidator

        with pytest.raises(ValueError, match="finite"):
            MinValidator(min_value=bad)

    @pytest.mark.parametrize("bad", [float("nan"), float("inf")])
    def test_a_non_finite_max_is_refused(self, bad):
        from heldtospec.validation.builtin_validators import MaxValidator

        with pytest.raises(ValueError, match="finite"):
            MaxValidator(max_value=bad)

    def test_a_non_numeric_bound_is_refused(self):
        from heldtospec.validation.builtin_validators import MinValidator

        with pytest.raises(ValueError, match="must be a number"):
            MinValidator(min_value="abc")

    def test_a_boolean_bound_is_refused(self):
        """`True` is an int in Python, and `min_value: true` is a config typo."""
        from heldtospec.validation.builtin_validators import MaxValidator

        with pytest.raises(ValueError, match="must be a number"):
            MaxValidator(max_value=True)

    def test_a_range_with_crossed_bounds_is_refused(self):
        from heldtospec.validation.builtin_validators import RangeValidator

        with pytest.raises(ValueError, match="no value can satisfy"):
            RangeValidator(min_value=10, max_value=1)

    def test_the_threshold_validator_guards_its_bounds_too(self):
        """Reachable from a config as `type: threshold`."""
        from heldtospec.validation.builtin_validators import ThresholdRuleValidator

        with pytest.raises(ValueError, match="finite"):
            ThresholdRuleValidator(min_value=float("nan"))

    def test_ordinary_bounds_still_build(self):
        """The risk of the guard is refusing configs that were fine."""
        from heldtospec.validation.builtin_validators import (
            MaxValidator,
            MinValidator,
            RangeValidator,
            ThresholdRuleValidator,
        )

        assert MinValidator(min_value=0).min_value == 0.0
        assert MaxValidator(max_value=-5).max_value == -5.0
        assert RangeValidator(min_value=0, max_value=100).max_value == 100.0
        assert RangeValidator(max_value=100).min_value is None
        assert ThresholdRuleValidator(eq_value=7).eq_value == 7.0
