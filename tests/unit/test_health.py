"""Unit tests for the health check module."""

import time
from http.client import HTTPConnection

import pytest

from heldtospec.health.server import HealthServer
from heldtospec.health.status import HealthStatus, ServiceState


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


def test_health_status_timestamps_are_utc_aware(health_status):
    health_status.record_run_start()
    health_status.record_run_complete(duration_ms=1)

    assert health_status._data.start_time.utcoffset() is not None
    assert health_status._data.last_run_time is not None
    assert health_status._data.last_run_time.utcoffset() is not None
    assert health_status._data.last_updated.utcoffset() is not None
    assert health_status.get_status_dict()["last_updated"].endswith("+00:00")


def test_failed_initialization_does_not_poison_the_singleton(monkeypatch):
    import heldtospec.health.status as status_module

    real_state = status_module._HealthStatusState
    attempts = 0

    def fail_once():
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("initialization failed")
        return real_state()

    with HealthStatus._lock:
        HealthStatus._instance = None
    monkeypatch.setattr(status_module, "_HealthStatusState", fail_once)

    with pytest.raises(RuntimeError, match="initialization failed"):
        HealthStatus()

    assert HealthStatus._instance is None
    assert HealthStatus().state == ServiceState.STARTING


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
    assert "heldtospec_run_count" in text

    # 4. /status
    conn.request("GET", "/status")
    resp = conn.getresponse()
    assert resp.status == 200
    assert resp.headers["Content-Type"] == "application/json"

    conn.close()


# --- Added by the health/ audit ---------------------------------------------
#
# The health subsystem was complete, thread-safe and wired to nothing. No
# production code called set_state / record_run_start / record_run_complete, so
# after a successful pipeline run the endpoints still answered:
#
#     /ready   -> 503  Starting
#     /status  -> {"state": "starting", "metrics": {"run_count": 0, ...}}
#     /metrics -> heldtospec_run_count 0
#
# A Kubernetes readiness probe pointed at heldtospec would never have passed, and a
# Prometheus scrape would have reported constant zeros forever.
#
# Separately, HealthServer bound its socket inside run() - on the background
# thread - under `except Exception` that only logged, so `start()` could not
# tell the caller the port was taken. With the default 8080 that is a routine
# collision, and the result is a liveness probe pointed at nothing while heldtospec
# reports no problem.


@pytest.fixture
def fresh_status():
    """The status is a process-wide singleton; reset it around each test."""
    from heldtospec.health.status import HealthStatus, _HealthStatusState

    status = HealthStatus()
    saved = status._data
    status._data = _HealthStatusState()
    yield status
    status._data = saved


class TestAPipelineRunUpdatesTheStatus:
    def _run_a_pipeline(self, tmp_path):
        import polars as pl

        from heldtospec.cli.config_loader import load_configs_from_paths
        from heldtospec.cli.runner import run_pipeline

        pl.DataFrame({"v": [1, 2, 3]}).write_csv(tmp_path / "x.csv")
        cfg = tmp_path / "c.yaml"
        cfg.write_text(
            f"""sources:
  - name: s
    files: [{{alias: main, path: {tmp_path}/x.csv}}]
validate:
  - name: t
    dataset: s
    scope: each_column
    checks: [row_count]
""",
            encoding="utf-8",
        )
        return run_pipeline(cfg=load_configs_from_paths([cfg]))

    def test_the_state_leaves_starting(self, tmp_path, fresh_status):
        from heldtospec.health.status import ServiceState

        assert fresh_status.state == ServiceState.STARTING
        self._run_a_pipeline(tmp_path)
        assert fresh_status.state == ServiceState.IDLE

    def test_the_run_is_counted(self, tmp_path, fresh_status):
        self._run_a_pipeline(tmp_path)
        assert fresh_status.metrics.run_count == 1

    def test_the_duration_is_recorded(self, tmp_path, fresh_status):
        self._run_a_pipeline(tmp_path)
        assert fresh_status.metrics.last_run_duration_ms > 0

    def test_a_failing_run_is_counted_as_an_error(self, tmp_path, fresh_status):
        import polars as pl

        from heldtospec.cli.config_loader import load_configs_from_paths
        from heldtospec.cli.runner import run_pipeline

        pl.DataFrame({"v": [1, 2, 3]}).write_csv(tmp_path / "x.csv")
        cfg = tmp_path / "c.yaml"
        cfg.write_text(
            f"""sources:
  - name: s
    files: [{{alias: main, path: {tmp_path}/x.csv}}]
validate:
  - name: t
    dataset: s
    scope: each_column
    checks: [row_count]
    thresholds: {{row_count: {{min: 1000}}}}
""",
            encoding="utf-8",
        )
        run_pipeline(cfg=load_configs_from_paths([cfg]))
        assert fresh_status.metrics.error_count == 1


class TestAFailedBindReachesTheCaller:
    def test_a_taken_port_raises_from_start(self):
        import socket

        from heldtospec.health import HealthServer

        blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        blocker.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        blocker.bind(("127.0.0.1", 0))
        blocker.listen(1)
        port = blocker.getsockname()[1]
        try:
            with pytest.raises(OSError):
                HealthServer(host="127.0.0.1", port=port).start()
        finally:
            blocker.close()

    def test_a_free_port_still_starts_and_serves(self):
        import socket
        import urllib.request

        from heldtospec.health import HealthServer

        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()

        server = HealthServer(host="127.0.0.1", port=port)
        server.start()
        try:
            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/health", timeout=5
            ) as response:
                assert response.status == 200
                assert response.read().decode() == "OK"
        finally:
            server.stop()
