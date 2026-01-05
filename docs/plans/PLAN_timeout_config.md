# Design: Timeout Configuration

**Status**: Draft  
**Priority**: Must  
**Complexity**: Medium  
**Author**: Quivra Team  
**Created**: 2026-01-05  

---

## 1. Problem Statement

Quivra has no timeout configuration for network or database operations:

1. **Hung connections** - A slow S3 bucket or unresponsive database can hang forever
2. **CI/CD timeouts** - Build systems may kill Quivra abruptly if it hangs
3. **No SLA guarantees** - Users can't ensure validation completes within a time budget
4. **Resource waste** - Long-running queries may consume resources indefinitely
5. **Poor error messages** - Users don't know *why* Quivra is hanging

## 2. Goals

- **G1**: Configurable timeout for remote file operations (S3, HTTP)
- **G2**: Configurable timeout for database queries
- **G3**: Configurable overall validation timeout
- **G4**: Clear error messages when timeouts occur
- **G5**: Support per-source timeout overrides

## 3. Non-Goals

- **NG1**: CPU time limits (OS-level concern)
- **NG2**: Memory limits (separate design doc)
- **NG3**: Query optimization (out of scope)

## 4. Technical Design

### 4.1 Timeout Hierarchy

```
┌─────────────────────────────────────────────────────────────┐
│              Global Timeout (validation_timeout)            │
│  ┌─────────────────────────────────────────────────────────┐ │
│  │           Connection Timeout (connect_timeout)          │ │
│  │  ┌─────────────────────────────────────────────────────┐ │ │
│  │  │        Read Timeout (read_timeout)                  │ │ │
│  │  │  ┌─────────────────────────────────────────────────┐ │ │ │
│  │  │  │    Query Timeout (query_timeout)                │ │ │ │
│  │  │  └─────────────────────────────────────────────────┘ │ │ │
│  │  └─────────────────────────────────────────────────────┘ │ │
│  └─────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────┘
```

### 4.2 Configuration Schema

```yaml
# quivra.yaml
runtime:
  timeouts:
    # Overall validation timeout (kills everything)
    validation: 3600  # 1 hour, 0 = no limit
    
    # Network timeouts (for S3, HTTP sources)
    network:
      connect: 30      # Connection establishment
      read: 300        # Per-read operation
      
    # Database timeouts
    database:
      connect: 30      # Connection establishment
      query: 600       # Individual query execution
      
# Per-source overrides
sources:
  - name: slow_source
    type: parquet
    path: s3://slow-bucket/data.parquet
    timeout:
      connect: 60
      read: 600
```

### 4.3 Core Components

#### 4.3.1 TimeoutConfig Class

```python
# src/quivra/timeout.py

from dataclasses import dataclass
from typing import Optional
import signal
from contextlib import contextmanager

@dataclass
class TimeoutConfig:
    """Timeout configuration for operations."""
    
    # Network timeouts
    connect_timeout: float = 30.0
    read_timeout: float = 300.0
    
    # Database timeouts
    db_connect_timeout: float = 30.0
    db_query_timeout: float = 600.0
    
    # Overall validation timeout
    validation_timeout: float = 0.0  # 0 = no limit
    
    @classmethod
    def from_config(cls, config: dict) -> "TimeoutConfig":
        timeouts = config.get("runtime", {}).get("timeouts", {})
        return cls(
            connect_timeout=timeouts.get("network", {}).get("connect", 30.0),
            read_timeout=timeouts.get("network", {}).get("read", 300.0),
            db_connect_timeout=timeouts.get("database", {}).get("connect", 30.0),
            db_query_timeout=timeouts.get("database", {}).get("query", 600.0),
            validation_timeout=timeouts.get("validation", 0.0),
        )

class TimeoutError(Exception):
    """Raised when an operation times out."""
    def __init__(self, operation: str, timeout: float):
        self.operation = operation
        self.timeout = timeout
        super().__init__(f"Operation '{operation}' timed out after {timeout}s")

@contextmanager
def timeout_context(seconds: float, operation: str = "operation"):
    """Context manager for timing out operations."""
    if seconds <= 0:
        yield
        return
    
    def handler(signum, frame):
        raise TimeoutError(operation, seconds)
    
    old_handler = signal.signal(signal.SIGALRM, handler)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old_handler)
```

#### 4.3.2 Network Timeout Integration

```python
# src/quivra/ingest/remote.py

import httpx
from quivra.timeout import TimeoutConfig

def fetch_remote_file(url: str, timeout_config: TimeoutConfig) -> bytes:
    """Fetch remote file with timeout handling."""
    timeout = httpx.Timeout(
        connect=timeout_config.connect_timeout,
        read=timeout_config.read_timeout,
    )
    
    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.get(url)
            response.raise_for_status()
            return response.content
    except httpx.ConnectTimeout:
        raise TimeoutError(f"connect to {url}", timeout_config.connect_timeout)
    except httpx.ReadTimeout:
        raise TimeoutError(f"read from {url}", timeout_config.read_timeout)
```

#### 4.3.3 Database Timeout Integration

```python
# src/quivra/db/query.py

import connectorx as cx
from quivra.timeout import TimeoutConfig, timeout_context

def execute_query(
    connection_string: str,
    query: str,
    timeout_config: TimeoutConfig,
) -> pl.DataFrame:
    """Execute database query with timeout."""
    
    # Connection timeout via SIGALRM
    with timeout_context(timeout_config.db_connect_timeout, "database connect"):
        # ConnectorX doesn't have native timeout, use signal-based
        pass
    
    # Query timeout via SIGALRM
    with timeout_context(timeout_config.db_query_timeout, "database query"):
        return cx.read_sql(connection_string, query, return_type="polars")
```

#### 4.3.4 Validation Timeout Integration

```python
# src/quivra/cli/main.py

from quivra.timeout import TimeoutConfig, timeout_context

@app.command()
def run(config_path: Path, timeout: Optional[int] = None):
    config = load_config(config_path)
    timeout_config = TimeoutConfig.from_config(config)
    
    # CLI override
    if timeout:
        timeout_config.validation_timeout = timeout
    
    with timeout_context(timeout_config.validation_timeout, "validation"):
        result = run_validation(config)
```

### 4.4 CLI Integration

```bash
# Use config file timeouts
quivra run config.yaml

# Override with CLI flag
quivra run config.yaml --timeout 300  # 5 minute overall timeout

# Per-operation timeout flags
quivra run config.yaml --connect-timeout 60 --read-timeout 600
```

### 4.5 Error Messages

```
TimeoutError: Operation 'connect to s3://bucket/file.parquet' timed out after 30.0s

Suggestions:
  - Check network connectivity to the S3 endpoint
  - Verify AWS credentials are configured correctly
  - Increase connect timeout in config: runtime.timeouts.network.connect
  - Use --connect-timeout flag: quivra run config.yaml --connect-timeout 60
```

### 4.6 Platform Considerations

| Platform | SIGALRM Support | Alternative |
|----------|-----------------|-------------|
| Linux | ✅ Full support | N/A |
| macOS | ✅ Full support | N/A |
| Windows | ❌ No SIGALRM | threading.Timer + exception |

#### Windows Fallback

```python
import threading
from typing import Optional

def timeout_context_windows(seconds: float, operation: str):
    """Windows-compatible timeout using threading."""
    timer: Optional[threading.Timer] = None
    
    def interrupt():
        import ctypes
        ctypes.pythonapi.PyThreadState_SetAsyncExc(
            ctypes.c_long(threading.main_thread().ident),
            ctypes.py_object(TimeoutError(operation, seconds))
        )
    
    if seconds > 0:
        timer = threading.Timer(seconds, interrupt)
        timer.start()
    try:
        yield
    finally:
        if timer:
            timer.cancel()
```

## 5. Implementation Plan

### Phase 1: Core Timeout Infrastructure (Must)
1. Create `src/quivra/timeout.py` with TimeoutConfig
2. Implement `timeout_context` for SIGALRM-based timeout
3. Add Windows fallback implementation

### Phase 2: Configuration (Must)
4. Add `runtime.timeouts` to config schema
5. Add per-source timeout overrides
6. Add CLI timeout flags

### Phase 3: Integration (Must)
7. Integrate with HTTP/S3 file loading
8. Integrate with database queries
9. Integrate with overall validation

### Phase 4: Error Messages (Should)
10. Create helpful timeout error messages
11. Add suggestions for common timeout issues
12. Document timeout configuration

## 6. Testing Strategy

### Unit Tests
- Test timeout_context with mock operations
- Test TimeoutConfig parsing
- Test per-source override merging

### Integration Tests
- Mock slow network endpoint, verify timeout fires
- Mock slow database query, verify timeout fires
- Test overall validation timeout

### Manual Testing
- Connect to intentionally slow endpoint
- Verify timeout fires at expected time
- Verify error message is helpful

## 7. Risks & Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| SIGALRM conflicts with other signal handlers | Medium | Careful handler chain management |
| Windows support complexity | Medium | Use threading fallback |
| Timeout during critical section (corruption) | Low | Ensure atomic operations before timeout |

## 8. Default Timeout Values

| Operation | Default | Rationale |
|-----------|---------|-----------|
| Network connect | 30s | Standard TCP timeout |
| Network read | 300s | Large files may take time |
| DB connect | 30s | Standard connection timeout |
| DB query | 600s | Complex queries need time |
| Overall validation | 0 (disabled) | User must opt-in |

---

## Tasks

| ID | Task | Complexity | Priority |
|----|------|------------|----------|
| 17.3.1 | Create `src/quivra/timeout.py` with TimeoutConfig | Medium | Must |
| 17.3.2 | Implement `timeout_context` using SIGALRM | Medium | Must |
| 17.3.3 | Implement Windows-compatible timeout fallback | Medium | Should |
| 17.3.4 | Add `runtime.timeouts` to config schema | Low | Must |
| 17.3.5 | Add per-source timeout overrides to config | Medium | Should |
| 17.3.6 | Add `--timeout` CLI flag for overall timeout | Low | Must |
| 17.3.7 | Add `--connect-timeout` and `--read-timeout` flags | Low | Should |
| 17.3.8 | Integrate timeout with HTTP/S3 file loading | Medium | Must |
| 17.3.9 | Integrate timeout with database queries | Medium | Should |
| 17.3.10 | Integrate timeout with overall validation | Low | Must |
| 17.3.11 | Create helpful timeout error messages | Low | Should |
| 17.3.12 | Write unit tests for timeout handling | Medium | Must |
| 17.3.13 | Write integration tests for timeout scenarios | Medium | Should |
| 17.3.14 | Document timeout configuration | Low | Should |
