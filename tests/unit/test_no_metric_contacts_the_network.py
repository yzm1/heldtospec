"""The privacy policy's central claim, held to the code.

`docs/PRIVACY.md` says HeldToSpec contacts nothing unless a network-backed feature
is explicitly configured, and lists what those are. Two claims in it are the
kind that rot silently:

* importing HeldToSpec - including full metric discovery, which imports every
  installed plugin's top-level code - contacts nothing; and
* `reasoning_quality_assessment_llm`, whose name says otherwise, scores text
  length locally and reaches no provider. A previous audit found that metric
  and its sibling `research_source_hallucination_proxy` both claiming an LLM
  they never called. If somebody later makes the name true, the policy needs
  to change with it, and this is what will say so.

Sockets are blocked outright rather than mocked at a library boundary, so a
call through `requests`, `urllib`, `httpx` or a vendored client is caught the
same way.
"""

import contextlib
import socket

import polars as pl
import pytest

import heldtospec.metrics  # noqa: F401  (populates the registry)
from heldtospec.metric_loader import discover_and_load_all_metrics

discover_and_load_all_metrics()


@pytest.fixture
def no_network(monkeypatch):
    """Make any outbound connection raise, and report what was attempted."""
    attempted: list = []

    def refuse_method(self, address, *args, **kwargs):
        attempted.append(address)
        raise AssertionError(f"unexpected network call to {address!r}")

    def refuse_function(address, *args, **kwargs):
        # `socket.create_connection` is a module function, not a method; giving
        # it the bound signature above made it raise TypeError instead, which
        # is not what this fixture promises to catch.
        attempted.append(address)
        raise AssertionError(f"unexpected network call to {address!r}")

    monkeypatch.setattr(socket.socket, "connect", refuse_method)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse_method)
    monkeypatch.setattr(socket, "create_connection", refuse_function)
    return attempted


#: The one metric that can open a connection, and only when asked. It is
#: swept like every other because with default parameters it declines to run
#: at all -- see `test_the_network_metric_declines_until_it_is_asked`.
NETWORK_CAPABLE = "research_source_url_validity"

#: Inputs chosen so metrics reach their work rather than erroring on the
#: schema: URLs for the source checks, prose for the reasoning checks, numbers
#: for the statistical core. A metric that errors has still not connected,
#: but a sweep where every metric errors proves nothing, which is what
#: `test_the_sweep_reaches_real_metric_work` refuses.
FRAMES = {
    "urls": {"source": ["https://example.com/paper", "http://example.org/x"]},
    "prose": {"reasoning": ["Because the Journal of Things Vol 3 reports it.", "S."]},
    "numbers": {"col": [1.0, 2.0, 3.0, 4.0, 5.0]},
}


def _sweepable() -> dict:
    """Every core metric that runs without required parameters.

    Scoped to the core package for the reason
    `test_scaling_a_column_moves_the_right_metrics.py` records: an installed
    extension adds metrics to the registry, and a sweep that is exhaustive
    only on some installs is a sweep whose result depends on the machine.
    The extensions carry their own suites.
    """
    from heldtospec.capabilities import MetricInputMode
    from heldtospec.registry import get_all_metadata

    found = {}
    for name, metadata in get_all_metadata().items():
        target = metadata.callable
        module = getattr(target, "__module__", None) or type(target).__module__
        if module.split(".", 1)[0] != "heldtospec":
            continue
        if any(spec.get("required") for spec in (metadata.parameters or {}).values()):
            continue
        if metadata.input_mode is MetricInputMode.PREDICTOR_TARGET:
            continue
        found[name] = metadata
    return found


SWEEPABLE = _sweepable()


def test_the_sweep_covers_the_whole_registry_not_a_handful():
    """This file used to name three metrics.

    Three of eighty-six, chosen because their *names* suggested a remote call
    -- which is the one property an added metric that phones home is least
    likely to have. `docs/PRIVACY.md` makes a claim about the product, not
    about three metrics, so the sweep is derived from the registry and a
    metric added tomorrow is covered the day it registers.
    """
    from heldtospec.registry import get_all_metadata

    core = {
        name
        for name, metadata in get_all_metadata().items()
        if (
            getattr(metadata.callable, "__module__", None)
            or type(metadata.callable).__module__
        ).split(".", 1)[0]
        == "heldtospec"
    }

    # Not a fixed number: the ones left out are those needing a required
    # parameter or a predictor/target pair, and both counts move as metrics
    # are added. What must hold is that the sweep is most of the registry
    # rather than a handful of it.
    assert len(SWEEPABLE) > len(core) // 2, f"{len(SWEEPABLE)} of {len(core)}"
    assert NETWORK_CAPABLE in SWEEPABLE, "the one that can connect must be swept too"


@pytest.mark.parametrize("metric_name", sorted(SWEEPABLE))
def test_no_metric_connects_with_its_default_parameters(metric_name, no_network):
    """The claim `docs/PRIVACY.md` makes, asked of every metric there is."""
    metadata = SWEEPABLE[metric_name]

    for shape in FRAMES.values():
        # An error is not a network call. What matters is the socket.
        with contextlib.suppress(Exception):
            metadata.callable(pl.LazyFrame(shape))

    assert no_network == [], (
        f"{metric_name} attempted {no_network} with default parameters. "
        "docs/PRIVACY.md says nothing is contacted unless a network-backed "
        "feature is explicitly configured."
    )


def test_the_sweep_reaches_real_metric_work():
    """A sweep in which every metric errors on the schema proves nothing.

    Without this, narrowing `FRAMES` to a single unusable column would leave
    every assertion above passing vacuously.
    """
    answered = 0
    for metadata in SWEEPABLE.values():
        for shape in FRAMES.values():
            try:
                outcome = metadata.callable(pl.LazyFrame(shape))
            except Exception:
                continue
            if outcome.error is None and outcome.value is not None:
                answered += 1
                break

    assert answered > len(SWEEPABLE) // 2, (
        f"only {answered} of {len(SWEEPABLE)} metrics produced an answer on "
        "these frames, so the sweep is mostly measuring schema errors"
    )


def test_the_network_metric_declines_until_it_is_asked(no_network):
    """Why the sweep above can include the one metric that opens sockets.

    It is opt-in: without `allow_network` it does not run, and says so in
    terms naming the parameter to set. That is what makes "nothing connects by
    default" a property of the product rather than of the metrics that happen
    to exist.
    """
    outcome = SWEEPABLE[NETWORK_CAPABLE].callable(pl.LazyFrame(FRAMES["urls"]))

    assert no_network == []
    assert outcome.value is None
    assert "allow_network" in str(outcome.error), outcome.error
    assert "outbound" in str(outcome.error).lower()


def test_the_socket_guard_actually_bites(no_network):
    """If the patching stopped working, every assertion here would pass."""
    with pytest.raises(AssertionError, match="unexpected network call"):
        socket.create_connection(("example.invalid", 80))
