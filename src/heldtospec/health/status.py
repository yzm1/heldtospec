"""
Health status tracking for HeldToSpec.
Provides a thread-safe singleton to track the application state for health checks.
"""

import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class ServiceState(Enum):
    """Enumeration of service states."""

    STARTING = "starting"
    IDLE = "idle"
    RUNNING = "running"
    ERROR = "error"
    STOPPING = "stopping"


@dataclass
class HealthMetrics:
    """Basic usage metrics."""

    run_count: int = 0
    error_count: int = 0
    last_run_duration_ms: float = 0.0


@dataclass
class _HealthStatusState:
    """Internal state storage."""

    state: ServiceState = ServiceState.STARTING
    last_updated: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    start_time: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    last_run_time: datetime | None = None
    last_error: str | None = None
    metrics: HealthMetrics = field(default_factory=HealthMetrics)


class HealthStatus:
    """Thread-safe singleton for tracking health status."""

    _instance: "HealthStatus | None" = None
    _lock = threading.Lock()
    _data: _HealthStatusState
    _data_lock: threading.RLock

    def __new__(cls) -> "HealthStatus":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    instance = super().__new__(cls)
                    instance._data = _HealthStatusState()
                    instance._data_lock = threading.RLock()
                    cls._instance = instance
        return cls._instance

    @property
    def state(self) -> ServiceState:
        """Get current service state."""
        with self._data_lock:
            return self._data.state

    @property
    def metrics(self) -> HealthMetrics:
        """Get current metrics."""
        with self._data_lock:
            # Return a copy to prevent modification
            m = self._data.metrics
            return HealthMetrics(
                run_count=m.run_count,
                error_count=m.error_count,
                last_run_duration_ms=m.last_run_duration_ms,
            )

    def set_state(self, state: ServiceState, error: str | None = None) -> None:
        """Update service state."""
        with self._data_lock:
            self._data.state = state
            self._data.last_updated = datetime.now(timezone.utc)
            if error:
                self._data.last_error = error
                self._data.state = ServiceState.ERROR

    def record_run_start(self) -> None:
        """Record the start of a run."""
        with self._data_lock:
            self._data.state = ServiceState.RUNNING
            self._data.last_run_time = datetime.now(timezone.utc)

    def record_run_complete(self, duration_ms: float, success: bool = True) -> None:
        """Record the completion of a run."""
        with self._data_lock:
            self._data.state = ServiceState.IDLE
            self._data.metrics.run_count += 1
            self._data.metrics.last_run_duration_ms = duration_ms
            if not success:
                self._data.metrics.error_count += 1
            self._data.last_updated = datetime.now(timezone.utc)

    def get_status_dict(self) -> dict[str, Any]:
        """Get a JSON-serializable status dictionary."""
        with self._data_lock:
            return {
                "state": self._data.state.value,
                "uptime_seconds": (
                    datetime.now(timezone.utc) - self._data.start_time
                ).total_seconds(),
                "last_updated": self._data.last_updated.isoformat(),
                "metrics": {
                    "run_count": self._data.metrics.run_count,
                    "error_count": self._data.metrics.error_count,
                    "last_run_duration_ms": self._data.metrics.last_run_duration_ms,
                },
            }
