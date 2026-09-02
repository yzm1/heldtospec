"""A parameter the metric cannot accept must fail, not be quietly dropped.

`execute_metric` used to handle an unexpected keyword argument *after* the
call: it caught the TypeError and retried the metric with **no parameters at
all**. Two things went wrong with that.

One wrong name discarded the correct ones with it, so the error named the wrong
problem::

    regex_match() got an unexpected keyword argument 'column'
    -> retry -> regex_match() missing 1 required positional argument: 'pattern'

And when every parameter of a metric is optional, the retry *succeeded*::

    correct parameter name   -> value=30.0 error=None
    MISTYPED parameter name  -> value=3.0  error=None

The user asked for `factor: 10.0`, got an answer computed with the default
`factor: 1.0`, and nothing in the result said so - the threshold was then
evaluated against a number nobody chose. Fourteen shipped metrics take only
optional parameters, so this was reachable rather than theoretical.
"""

import polars as pl
import pytest


@pytest.fixture
def scaled_count():
    """A metric whose only parameter is optional - the dangerous shape.

    Registered through `register_test_metric`, which hands back a callable
    that removes it again. Registering directly leaked
    `demo_scaled_count_for_test` into the process-global registry for the rest
    of the session: harmless for this file, and enough to fail a sweep in
    another one that asks "is every registered metric documented?" -- green on
    its own, red in the full suite, for a reason neither file mentions.
    """
    from heldtospec.metric_loader import discover_and_load_all_metrics
    from heldtospec.registry import _REGISTRY, get_all_metrics, register

    discover_and_load_all_metrics()

    @register(
        description="demo",
        parameters={"factor": {"type": float, "required": False, "default": 1.0}},
    )
    def demo_scaled_count_for_test(df, factor: float = 1.0) -> float:
        return float(df.select(pl.len()).collect().item()) * factor

    # `heldtospec.testing.register_test_metric` returns an undo, but takes no
    # `parameters`, and the optional-parameter shape is the whole subject
    # here. So the real decorator is used and the entry removed by hand.
    try:
        yield get_all_metrics()["demo_scaled_count_for_test"]
    finally:
        _REGISTRY.pop("demo_scaled_count_for_test", None)


@pytest.fixture
def frame():
    return pl.DataFrame({"v": [1, 2, 3]}).lazy()


class TestAMistypedParameterIsNotSilentlyIgnored:
    def test_the_correct_name_is_used(self, scaled_count, frame):
        from heldtospec.execution.runner import execute_metric

        result, _ = execute_metric(
            "demo_scaled_count_for_test", scaled_count, frame, {"factor": 10.0}, "t"
        )
        assert result.value == 30.0
        assert result.error is None

    def test_a_mistyped_name_does_not_return_a_default_computed_value(
        self, scaled_count, frame
    ):
        from heldtospec.execution.runner import execute_metric

        result, _ = execute_metric(
            "demo_scaled_count_for_test", scaled_count, frame, {"factr": 10.0}, "t"
        )
        assert result.value is None, (
            f"returned {result.value} - a number computed with the default, "
            "not what was configured"
        )
        assert result.error is not None

    def test_the_error_names_the_offending_parameter(self, scaled_count, frame):
        from heldtospec.execution.runner import execute_metric

        result, _ = execute_metric(
            "demo_scaled_count_for_test", scaled_count, frame, {"factr": 10.0}, "t"
        )
        assert "'factr'" in result.error
        assert "factor" in result.error

    def test_passing_no_parameters_still_works(self, scaled_count, frame):
        """Metrics with all-optional parameters must still run bare."""
        from heldtospec.execution.runner import execute_metric

        result, _ = execute_metric(
            "demo_scaled_count_for_test", scaled_count, frame, {}, "t"
        )
        assert result.value == 3.0
        assert result.error is None


class TestOneWrongNameDoesNotDiscardTheCorrectOnes:
    def test_the_error_names_the_unknown_parameter_not_the_known_one(self):
        from heldtospec.execution.runner import execute_metric
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_all_metrics

        discover_and_load_all_metrics()
        result, _ = execute_metric(
            "regex_match",
            get_all_metrics()["regex_match"],
            pl.DataFrame({"v": ["ABC"]}).lazy(),
            {"column": "v", "pattern": "^[A-Z]+$"},
            "t",
        )
        assert "'column'" in result.error
        assert "missing 1 required positional argument" not in result.error

    def test_a_metric_taking_no_parameters_rejects_them(self):
        from heldtospec.execution.runner import execute_metric
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_all_metrics

        discover_and_load_all_metrics()
        result, _ = execute_metric(
            "row_count",
            get_all_metrics()["row_count"],
            pl.DataFrame({"v": [1, 2]}).lazy(),
            {"nonsense": 1},
            "t",
        )
        assert result.value is None
        assert "'nonsense'" in result.error

    def test_a_metric_with_var_kwargs_accepts_anything(self):
        """**kwargs means the metric opted into unknown names."""
        from heldtospec.execution.runner import execute_metric

        def flexible(df, **kwargs):
            return float(len(kwargs))

        result, _ = execute_metric(
            "flexible", flexible, pl.DataFrame({"v": [1]}).lazy(), {"a": 1, "b": 2}, "t"
        )
        assert result.value == 2.0
        assert result.error is None
