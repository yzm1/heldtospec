"""Unit tests for the health check module."""

import threading
import time
from http.client import HTTPConnection
from unittest.mock import MagicMock, patch

import pytest

from quivra.health.server import HealthServer
from quivra.health.status import HealthStatus, ServiceState


@pytest.fixture
def health_status():
    """Reset HealthStatus singleton."""
    # Reset singleton logic is tricky, usually we iterate vars.
    # But here we can just execute logic on the instance.
    # Reset internal state
    with HealthStatus._lock:
        HealthStatus._instance = None
    # Re-instantiate
    new_status = HealthStatus()
    return new_status


def test_health_status_singleton(health_status):
    """Test that HealthStatus is a singleton."""
    s1 = HealthStatus()
    s2 = HealthStatus()
    assert s1 is s2
    assert s1.state == ServiceState.STARTING


def test_health_status_transitions(health_status):
    """Test state transitions."""
    health_status.set_state(ServiceState.IDLE)
    assert health_status.state == ServiceState.IDLE

    health_status.record_run_start()
    assert health_status.state == ServiceState.RUNNING

    health_status.record_run_complete(duration_ms=100, success=True)
    assert health_status.state == ServiceState.IDLE
    assert health_status.metrics.run_count == 1

    health_status.record_run_complete(duration_ms=100, success=False)
    assert health_status.metrics.error_count == 1
    assert health_status.metrics.run_count == 2


@pytest.fixture
def health_server():
    """Start and stop a health server."""
    # Use a random port or non-standard port to avoid conflicts
    server = HealthServer(port=0)  # Port 0 lets OS pick
    server.start()
    # Wait for server to bind
    time.sleep(0.5)

    yield server

    server.stop()
    server.join(timeout=2)


def test_health_server_endpoints(health_server, health_status):
    """Test HTTP endpoints."""
    # Get the actual port
    assert health_server.server is not None
    port = health_server.server.server_address[1]

    conn = HTTPConnection(f"localhost:{port}", timeout=2)

    # 1. /health
    conn.request("GET", "/health")
    resp = conn.getresponse()
    assert resp.status == 200
    assert resp.read().decode() == "OK"

    # 2. /ready (default STARTING -> 503)
    conn.request("GET", "/ready")
    resp = conn.getresponse()
    assert resp.status == 503
    assert resp.read().decode() == "Starting"

    # Update to IDLE
    health_status.set_state(ServiceState.IDLE)
    conn.request("GET", "/ready")
    resp = conn.getresponse()
    assert resp.status == 200

    # 3. /metrics
    conn.request("GET", "/metrics")
    resp = conn.getresponse()
    assert resp.status == 200
    text = resp.read().decode()
    assert "quivra_run_count" in text

    # 4. /status
    conn.request("GET", "/status")
    resp = conn.getresponse()
    assert resp.status == 200
    assert resp.headers["Content-Type"] == "application/json"

    conn.close()
