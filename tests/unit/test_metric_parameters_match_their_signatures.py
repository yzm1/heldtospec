"""A metric's declared parameters must match the arguments it really takes.

`@register(parameters={...})` is the registry's description of what a metric
needs. Five metrics took a mandatory argument and declared nothing at all:

    @register
    class SchemaMatch:
        def __call__(self, df, expected_schema): ...

`schema_match`, `column_existence`, `no_extra_columns`, `schema_drift` and
`primary_key_valid` each documented the argument in a docstring and nowhere a
machine could read it.

The visible cost was in the test suite, not the product. `tests/property/
test_no_metric_returns_a_silent_nan.py` selects the metrics it can run by
filtering out anything with a *declared* required parameter. With nothing
declared, all five looked runnable, were called with a bare frame, raised
`MetricError`, and were swallowed by that test's `except Exception: return` -
which is correct for its own contract but meant five metrics counted toward a
sweep that never exercised them. The vacuity trap of findings 413, 417 and 429,
reached from a new direction: not a check with nothing to check, but a check
whose subjects quietly excused themselves.

The runtime supplies exactly three things a signature does not have to declare:
the data input, positionally (one frame, or the predictor/target pair); and
`references` and `streaming`, injected by name when the signature accepts them -
see `execution/runner.py`. Everything else comes from the user's config.
"""

import inspect

import pytest

from heldtospec.capabilities import MetricInputMode
from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.registry import _REGISTRY

#: Injected by `execute_metric` when the signature accepts them, so they are
#: never the user's to supply.
RUNTIME_INJECTED = {"references", "streaming"}


@pytest.fixture(scope="module", autouse=True)
def loaded():
    discover_and_load_all_metrics()


def _signature_of(metadata):
    # `inspect.signature` follows a callable object to its `__call__` and drops
    # the bound `self`, so a class-based metric and a plain function both report
    # the arguments a caller actually passes.
    return inspect.signature(
        getattr(metadata.callable, "__wrapped__", metadata.callable)
    )


def _user_supplied_parameters(metadata):
    """The parameters a config has to provide, and whether each is mandatory."""
    positional = [
        p
        for p in _signature_of(metadata).parameters.values()
        if p.name != "self" and p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)
    ]
    data_arity = 2 if metadata.input_mode is MetricInputMode.PREDICTOR_TARGET else 1
    return {
        p.name: p.default is inspect.Parameter.empty
        for p in positional[data_arity:]
        if p.name not in RUNTIME_INJECTED
    }


def test_the_sweep_has_metrics_to_examine():
    """Without this, a registry that failed to load reports success."""
    assert len(_REGISTRY) >= 50, len(_REGISTRY)


def test_every_mandatory_argument_is_declared_required():
    offenders = {}
    for name, metadata in sorted(_REGISTRY.items()):
        mandatory = {
            param
            for param, required in _user_supplied_parameters(metadata).items()
            if required
        }
        declared = {
            param
            for param, spec in (metadata.parameters or {}).items()
            if spec.get("required")
        }
        if mandatory - declared:
            offenders[name] = sorted(mandatory - declared)
    assert not offenders, (
        f"metrics taking a mandatory argument they do not declare: {offenders}. "
        "Anything filtering on declared parameters - the silent-NaN sweep, for "
        "one - will treat these as runnable and skip them when they raise."
    )


def test_no_metric_declares_a_parameter_it_cannot_accept():
    """The converse. A declared name that the signature has no slot for is a
    config option the user can set and the metric will never see - unless the
    metric takes `**kwargs`, where any name is legitimately accepted."""
    offenders = {}
    for name, metadata in sorted(_REGISTRY.items()):
        signature = _signature_of(metadata)
        if any(
            p.kind is inspect.Parameter.VAR_KEYWORD
            for p in signature.parameters.values()
        ):
            continue
        accepted = set(signature.parameters) | RUNTIME_INJECTED
        declared = set(metadata.parameters or {})
        if declared - accepted:
            offenders[name] = sorted(declared - accepted)
    assert not offenders, f"declared parameters the metric cannot accept: {offenders}"
