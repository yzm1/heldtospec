"""
Minimal HTTP server for health checks and metrics.
Runs in a background thread to avoid blocking the main execution.
"""

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, ClassVar

from ..log import logger
from .status import HealthStatus, ServiceState


class _HealthHTTPServer(ThreadingHTTPServer):
    # HTTPServer sets SO_REUSEADDR. On Linux and macOS that only allows a
    # quick rebind after a restart, but on Windows it lets a second socket
    # bind a port that is already in use, so a taken port neither failed nor
    # served our probe. Without it Windows refuses the bind, as the others do.
    allow_reuse_address = sys.platform != "win32"


class HealthRequestHandler(BaseHTTPRequestHandler):
    """Handles health check HTTP requests."""

    # Map paths to handler methods
    # Using ClassVar to mock in tests if needed
    endpoints: ClassVar[dict[str, str]] = {
        "/health": "handle_health",
        "/ready": "handle_ready",
        "/metrics": "handle_metrics",
        "/status": "handle_status",
    }

    def do_GET(self) -> None:  # noqa: N802
        """Handle GET requests."""
        # Normalize path (remove query params)
        path = self.path.split("?")[0]

        handler_name = self.endpoints.get(path)
        if handler_name and hasattr(self, handler_name):
            try:
                getattr(self, handler_name)()
            except Exception as e:
                logger.error(f"Error handling request to {path}: {e}")
                self.send_error(500, "Internal Server Error")
        else:
            self.send_error(404, "Not Found")

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        """Suppress default logging to stdout/stderr."""
        pass

    def _send_json(self, data: dict[str, Any], status: int = 200) -> None:
        """Send JSON response."""
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode("utf-8"))

    def _send_text(
        self, text: str, status: int = 200, content_type: str = "text/plain"
    ) -> None:
        """Send text response."""
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.end_headers()
        self.wfile.write(text.encode("utf-8"))

    def handle_health(self) -> None:
        """Liveness probe. Returns 200 if server is running."""
        # Simple check: if we are handling requests, we are alive.
        self._send_text("OK")

    def handle_ready(self) -> None:
        """Readiness probe. Returns 200 if logic is ready, 503 if starting."""
        status = HealthStatus()
        state = status.state

        if state == ServiceState.STARTING:
            self._send_text("Starting", status=503)
        # We consider IDLE, RUNNING, and even ERROR (if transient) as ready to accept commands?
        # Usually readiness means "ready to accept traffic". In CLI/Job context, it might mean "initialized".
        else:
            self._send_text("Ready")

    def handle_status(self) -> None:
        """Detailed JSON status."""
        status = HealthStatus()
        self._send_json(status.get_status_dict())

    def handle_metrics(self) -> None:
        """Prometheus-compatible metrics."""
        status = HealthStatus()
        metrics = status.get_status_dict()
        data = metrics["metrics"]

        lines = [
            "# HELP heldtospec_run_count Total number of pipeline runs",
            "# TYPE heldtospec_run_count counter",
            f"heldtospec_run_count {data['run_count']}",
            "# HELP heldtospec_error_count Total number of failed runs",
            "# TYPE heldtospec_error_count counter",
            f"heldtospec_error_count {data['error_count']}",
            "# HELP heldtospec_last_run_duration_ms Duration of last run in ms",
            "# TYPE heldtospec_last_run_duration_ms gauge",
            f"heldtospec_last_run_duration_ms {data['last_run_duration_ms']}",
            "# HELP heldtospec_uptime_seconds Seconds since process start",
            "# TYPE heldtospec_uptime_seconds gauge",
            f"heldtospec_uptime_seconds {metrics['uptime_seconds']}",
        ]

        content = "\n".join(lines) + "\n"
        self._send_text(content, content_type="text/plain; version=0.0.4")


#: Addresses that publish the server beyond this machine. Named rather than
#: written inline so the literals live in one place, which is also the only
#: place the "hardcoded bind all interfaces" linters need telling that this is
#: the warning condition and not a default. Bandit prints an informational
#: "nosec encountered, but no failed test" line here, which is wrong and was
#: checked rather than believed: removing the `nosec` makes B104 fire and the
#: run exit 1. Bandit needs the suppression and reports it as unneeded in the
#: same run. The line is informational and does not affect the exit code,
#: which is what CI gates on.
_BINDS_EVERY_INTERFACE = ("0.0.0.0", "::")  # noqa: S104  # nosec B104


class HealthServer(threading.Thread):
    """Background thread running the HTTP server."""

    def __init__(self, host: str = "127.0.0.1", port: int = 8080) -> None:
        super().__init__(daemon=True)
        if host in _BINDS_EVERY_INTERFACE:
            logger.warning(
                "Health server binding to %s: /health, /ready and /metrics "
                "will be reachable from every interface on this host. Use "
                "127.0.0.1 unless something outside this machine needs them.",
                host,
            )
        self.host = host
        self.port = port
        self.server: ThreadingHTTPServer | None = None

    def start(self) -> None:
        """Bind the socket here, then serve in the background thread.

        Binding used to happen inside `run()`, i.e. on the background thread,
        wrapped in `except Exception` that only logged. `Thread.start()`
        returns immediately and cannot report what the thread later discovers,
        so the caller had no way to know the server was not listening:

            ERROR Health server failed to start: [Errno 98] Address already in use
            start() returned; caller sees is_alive() = True
            probe failed: TimeoutError

        With the default port 8080 that is a routine collision, and the
        consequence is a liveness probe pointed at nothing while heldtospec itself
        reports no problem. Binding on the caller's thread means the error
        surfaces where it can be handled.
        """
        self.server = _HealthHTTPServer((self.host, self.port), HealthRequestHandler)
        logger.info(f"Health server listening on {self.host}:{self.port}")
        super().start()

    def run(self) -> None:
        if self.server is None:  # pragma: no cover - start() always sets it
            return
        try:
            self.server.serve_forever()
        except Exception as e:
            logger.error(f"Health server stopped serving: {e}")

    def stop(self) -> None:
        """Stop the server."""
        if self.server:
            logger.info("Stopping health server...")
            self.server.shutdown()
            self.server.server_close()
