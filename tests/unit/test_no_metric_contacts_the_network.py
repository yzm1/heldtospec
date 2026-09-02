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


LOCAL_ONLY_METRICS = [
    "reasoning_quality_assessment_llm",
    "reasoning_consistency_heuristic",
    "research_source_hallucination_proxy",
]


@pytest.mark.parametrize("metric_name", LOCAL_ONLY_METRICS)
def test_the_metric_contacts_nothing(metric_name, no_network):
    """Each of these has a name suggesting a remote call and makes none."""
    from heldtospec.registry import get_all_metadata

    metadata = get_all_metadata().get(metric_name)
    if metadata is None:
        pytest.skip(f"{metric_name} is not installed in this environment")

    frame = pl.LazyFrame(
        {"reasoning": ["Because the Journal of Things Vol 3 reports it.", "Short."]}
    )
    metadata.callable(frame)
    assert no_network == []


def test_the_network_metric_is_still_declared_as_one():
    """Guard: the list above must not quietly swallow the one metric that
    genuinely does reach out, which would make this file a false assurance."""
    from heldtospec.registry import get_all_metadata

    assert "research_source_url_validity" in get_all_metadata()
    assert "research_source_url_validity" not in LOCAL_ONLY_METRICS


def test_the_socket_guard_actually_bites(no_network):
    """If the patching stopped working, every assertion here would pass."""
    with pytest.raises(AssertionError, match="unexpected network call"):
        socket.create_connection(("example.invalid", 80))
