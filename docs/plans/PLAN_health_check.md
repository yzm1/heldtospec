# Design: Health Check Endpoint

**Status**: Draft  
**Priority**: Could  
**Complexity**: Medium  
**Author**: Quivra Team  
**Created**: 2026-01-05  

---

## 1. Problem Statement

Quivra has no health check mechanism for long-running or service modes:

1. **No liveness probe** - Kubernetes can't check if Quivra is alive
2. **No readiness probe** - Can't tell if Quivra is ready for work
3. **No metrics endpoint** - No Prometheus-compatible metrics
4. **Container orchestration** - Hard to integrate with k8s, Docker Swarm
5. **Monitoring blind spots** - No visibility into running Quivra instances

## 2. Goals

- **G1**: HTTP health endpoint for container orchestration
- **G2**: Liveness and readiness probes
- **G3**: Basic metrics endpoint (Prometheus-compatible)
- **G4**: Minimal resource footprint
- **G5**: Optional (disabled by default)

## 3. Non-Goals

- **NG1**: Full web server/dashboard
- **NG2**: REST API for job management
- **NG3**: Real-time streaming results

## 4. Technical Design

### 4.1 Health Check Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                   Quivra Health Server                      │
│  ┌─────────────────────────────────────────────────────────┐ │
│  │                 HTTP Server (minimal)                   │ │
│  │  - /health (liveness)                                   │ │
│  │  - /ready (readiness)                                   │ │
│  │  - /metrics (prometheus)                                │ │
│  └─────────────────────────────────────────────────────────┘ │
│                            ↓                                 │
│  ┌─────────────────────────────────────────────────────────┐ │
│  │              Health Status Provider                     │ │
│  │  - current_state: idle | running | error                │ │
│  │  - last_run_time                                        │ │
│  │  - metrics: run_count, error_count, duration            │ │
│  └─────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────┘
```

### 4.2 Endpoints

| Endpoint | Purpose | Response |
|----------|---------|----------|
| `/health` | Liveness probe | `200 OK` if process alive |
| `/ready` | Readiness probe | `200 OK` if ready for work |
| `/metrics` | Prometheus metrics | Text-based metrics |
| `/status` | Detailed status | JSON status object |

### 4.3 Configuration Schema

```yaml
# quivra.yaml
runtime:
  health:
    enabled: false  # Disabled by default
    port: 8080
    host: "0.0.0.0"  # Bind address
    endpoints:
      health: /health
      ready: /ready
      metrics: /metrics
```

### 4.4 Core Components

#### 4.4.1 HealthStatus

```python
# src/quivra/health/status.py

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional
import threading

class ServiceState(Enum):
    STARTING = "starting"
    IDLE = "idle"
    RUNNING = "running"
    ERROR = "error"
    STOPPING = "stopping"

@dataclass
class HealthMetrics:
    """Metrics for health reporting."""
    
    total_runs: int = 0
    successful_runs: int = 0
    failed_runs: int = 0
    total_duration_seconds: float = 0.0
    last_run_duration_seconds: float = 0.0
    last_run_time: Optional[datetime] = None
    last_error: Optional[str] = None

class HealthStatus:
    """Global health status singleton."""
    
    _instance: Optional["HealthStatus"] = None
    _lock = threading.Lock()
    
    def __init__(self):
        self.state = ServiceState.STARTING
        self.metrics = HealthMetrics()
        self.start_time = datetime.utcnow()
        self._lock = threading.Lock()
    
    @classmethod
    def get_instance(cls) -> "HealthStatus":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance
    
    def set_state(self, state: ServiceState):
        with self._lock:
            self.state = state
    
    def record_run(self, success: bool, duration: float, error: Optional[str] = None):
        with self._lock:
            self.metrics.total_runs += 1
            self.metrics.total_duration_seconds += duration
            self.metrics.last_run_duration_seconds = duration
            self.metrics.last_run_time = datetime.utcnow()
            
            if success:
                self.metrics.successful_runs += 1
            else:
                self.metrics.failed_runs += 1
                self.metrics.last_error = error
    
    def is_healthy(self) -> bool:
        return self.state not in (ServiceState.ERROR,)
    
    def is_ready(self) -> bool:
        return self.state in (ServiceState.IDLE, ServiceState.RUNNING)
    
    def uptime_seconds(self) -> float:
        return (datetime.utcnow() - self.start_time).total_seconds()
```

#### 4.4.2 Health Server

```python
# src/quivra/health/server.py

from http.server import HTTPServer, BaseHTTPRequestHandler
import json
import threading
from typing import Optional

class HealthHandler(BaseHTTPRequestHandler):
    """HTTP handler for health endpoints."""
    
    health_status: "HealthStatus" = None
    
    def do_GET(self):
        if self.path == "/health":
            self._handle_health()
        elif self.path == "/ready":
            self._handle_ready()
        elif self.path == "/metrics":
            self._handle_metrics()
        elif self.path == "/status":
            self._handle_status()
        else:
            self.send_error(404)
    
    def _handle_health(self):
        """Liveness probe - is the process alive?"""
        if self.health_status.is_healthy():
            self._send_json(200, {"status": "healthy"})
        else:
            self._send_json(503, {"status": "unhealthy"})
    
    def _handle_ready(self):
        """Readiness probe - is the service ready for work?"""
        if self.health_status.is_ready():
            self._send_json(200, {"status": "ready"})
        else:
            self._send_json(503, {"status": "not_ready"})
    
    def _handle_metrics(self):
        """Prometheus metrics endpoint."""
        metrics = self.health_status.metrics
        uptime = self.health_status.uptime_seconds()
        
        output = [
            f"# HELP quivra_uptime_seconds Time since service start",
            f"# TYPE quivra_uptime_seconds gauge",
            f"quivra_uptime_seconds {uptime:.2f}",
            "",
            f"# HELP quivra_runs_total Total validation runs",
            f"# TYPE quivra_runs_total counter",
            f'quivra_runs_total{{result="success"}} {metrics.successful_runs}',
            f'quivra_runs_total{{result="failure"}} {metrics.failed_runs}',
            "",
            f"# HELP quivra_run_duration_seconds Duration of last run",
            f"# TYPE quivra_run_duration_seconds gauge",
            f"quivra_run_duration_seconds {metrics.last_run_duration_seconds:.3f}",
        ]
        
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write("\n".join(output).encode())
    
    def _handle_status(self):
        """Detailed status endpoint."""
        status = {
            "state": self.health_status.state.value,
            "uptime_seconds": self.health_status.uptime_seconds(),
            "metrics": {
                "total_runs": self.health_status.metrics.total_runs,
                "successful_runs": self.health_status.metrics.successful_runs,
                "failed_runs": self.health_status.metrics.failed_runs,
                "last_run_duration": self.health_status.metrics.last_run_duration_seconds,
            }
        }
        self._send_json(200, status)
    
    def _send_json(self, code: int, data: dict):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())
    
    def log_message(self, format, *args):
        pass  # Suppress request logging


class HealthServer:
    """Background HTTP server for health checks."""
    
    def __init__(self, host: str = "0.0.0.0", port: int = 8080):
        self.host = host
        self.port = port
        self._server: Optional[HTTPServer] = None
        self._thread: Optional[threading.Thread] = None
    
    def start(self):
        """Start health server in background thread."""
        HealthHandler.health_status = HealthStatus.get_instance()
        self._server = HTTPServer((self.host, self.port), HealthHandler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
    
    def stop(self):
        """Stop health server."""
        if self._server:
            self._server.shutdown()
            self._thread.join(timeout=5.0)
```

### 4.5 CLI Integration

```bash
# Enable health server for long-running mode
quivra run config.yaml --watch --health-port 8080

# Kubernetes deployment example
# livenessProbe:
#   httpGet:
#     path: /health
#     port: 8080
# readinessProbe:
#   httpGet:
#     path: /ready
#     port: 8080
```

### 4.6 Kubernetes Example

```yaml
# kubernetes/deployment.yaml
apiVersion: apps/v1
kind: Deployment
spec:
  template:
    spec:
      containers:
        - name: quivra
          command: ["quivra", "run", "config.yaml", "--watch", "--health-port", "8080"]
          ports:
            - containerPort: 8080
              name: health
          livenessProbe:
            httpGet:
              path: /health
              port: health
            initialDelaySeconds: 5
            periodSeconds: 10
          readinessProbe:
            httpGet:
              path: /ready
              port: health
            initialDelaySeconds: 5
            periodSeconds: 5
```

## 5. Implementation Plan

### Phase 1: Core Health Status (Should)
1. Create `src/quivra/health/` package
2. Implement HealthStatus singleton
3. Implement ServiceState enum

### Phase 2: HTTP Server (Should)
4. Implement minimal HTTP server
5. Add /health endpoint
6. Add /ready endpoint

### Phase 3: Metrics (Could)
7. Add /metrics endpoint (Prometheus format)
8. Add /status endpoint (JSON)

### Phase 4: Integration (Could)
9. Add --health-port CLI flag
10. Integrate with watch mode
11. Document Kubernetes usage

## 6. Testing Strategy

### Unit Tests
- Test health status transitions
- Test metrics recording
- Test endpoint responses

### Integration Tests
- Start server, check endpoints
- Test readiness transitions
- Verify Prometheus format

---

## Tasks

| ID | Task | Complexity | Priority |
|----|------|------------|----------|
| 17.16.1 | Create `src/quivra/health/` package | Low | Should |
| 17.16.2 | Implement HealthStatus singleton | Medium | Should |
| 17.16.3 | Implement ServiceState enum | Low | Should |
| 17.16.4 | Implement minimal HTTP server | Medium | Should |
| 17.16.5 | Add /health liveness endpoint | Low | Should |
| 17.16.6 | Add /ready readiness endpoint | Low | Should |
| 17.16.7 | Add /metrics Prometheus endpoint | Medium | Could |
| 17.16.8 | Add /status JSON endpoint | Low | Could |
| 17.16.9 | Add --health-port CLI flag | Low | Should |
| 17.16.10 | Integrate with watch mode | Medium | Could |
| 17.16.11 | Add `runtime.health` config schema | Low | Could |
| 17.16.12 | Write unit tests for health endpoints | Medium | Should |
| 17.16.13 | Document Kubernetes integration | Low | Should |
