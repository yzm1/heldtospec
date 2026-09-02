"""The health server must not publish itself to every interface by default.

`HealthConfig.host` and `HealthServer.__init__` both defaulted to "0.0.0.0",
so enabling the health server published `/health`, `/ready` and `/metrics` to
every interface the host has — on a laptop or a shared CI runner, that means
the network. It is opt-in, which limits the blast radius, but a default that
has to be narrowed is the wrong way round.

Loopback is now the default. A container probe that genuinely needs the
endpoint from outside the process sets `host: 0.0.0.0` deliberately, and the
server says so in the log when it does, so a wide bind is visible rather than
silent.

Found by `bandit` (B104), which is the point of running it: this is exactly
the kind of default nobody re-reads once it is written.
"""

import logging

import pytest

from heldtospec.config.models import HealthConfig
from heldtospec.health.server import HealthServer


def test_the_config_default_is_loopback():
    assert HealthConfig().host == "127.0.0.1"


def test_the_server_default_is_loopback():
    assert HealthServer().host == "127.0.0.1"


@pytest.mark.parametrize("wide", ["0.0.0.0", "::"])
def test_a_wide_bind_is_still_allowed(wide):
    """Containers need it; the point is that it must be asked for."""
    assert HealthServer(host=wide).host == wide


@pytest.mark.parametrize("wide", ["0.0.0.0", "::"])
def test_a_wide_bind_is_announced(caplog, wide):
    """Silent is the failure mode: nobody audits a default they cannot see."""
    with caplog.at_level(logging.WARNING):
        HealthServer(host=wide)

    # `record.message` only exists once a record has been formatted;
    # `getMessage()` is what interpolates the args.
    messages = [record.getMessage() for record in caplog.records]
    assert any(wide in message for message in messages), (
        f"binding {wide} produced no warning: {messages}"
    )


def test_loopback_is_not_announced(caplog):
    """Guard: warning on every bind would make the warning meaningless."""
    with caplog.at_level(logging.WARNING):
        HealthServer(host="127.0.0.1")

    assert not [r for r in caplog.records if "every interface" in str(r.msg)]
