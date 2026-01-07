# Design: Resource Cleanup on Error

**Status**: Draft  
**Priority**: Should  
**Complexity**: Medium  
**Author**: Quivra Team  
**Created**: 2026-01-05  

---

## 1. Problem Statement

Quivra lacks proper resource cleanup when errors occur:

1. **DB connections leak** - Connections not closed on exception
2. **Temp files remain** - Temporary files left on disk after errors
3. **File handles orphaned** - Open files not closed on crash
4. **Memory not freed** - Large DataFrames held after failure
5. **Inconsistent cleanup** - Some paths clean up, others don't

## 2. Goals

- **G1**: Guaranteed cleanup of all resources on any exit
- **G2**: Context managers for all resource types
- **G3**: Cleanup hooks for custom resources
- **G4**: Cleanup on SIGINT/SIGTERM
- **G5**: Cleanup audit trail (logging)

## 3. Non-Goals

- **NG1**: Transaction rollback (DB responsibility)
- **NG2**: Distributed cleanup
- **NG3**: Crash recovery/persistence

## 4. Technical Design

### 4.1 Cleanup Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                   Resource Cleanup System                    │
│                                                              │
│  ┌─────────────────────────────────────────────────────────┐ │
│  │              CleanupRegistry (Singleton)                │ │
│  │  - register(resource, cleanup_fn)                       │ │
│  │  - cleanup_all()                                        │ │
│  │  - @atexit registered                                   │ │
│  └─────────────────────────────────────────────────────────┘ │
│                            ↓                                 │
│  ┌─────────────────────────────────────────────────────────┐ │
│  │                   Resource Types                        │ │
│  │  - TempFileResource                                     │ │
│  │  - DatabaseResource                                     │ │
│  │  - FileHandleResource                                   │ │
│  │  - DataFrameResource                                    │ │
│  │  - CustomResource                                       │ │
│  └─────────────────────────────────────────────────────────┘ │
│                            ↓                                 │
│  ┌─────────────────────────────────────────────────────────┐ │
│  │              Cleanup Context Manager                    │ │
│  │  with cleanup_scope():                                  │ │
│  │      # resources auto-registered                        │ │
│  │      # cleanup on exit or exception                     │ │
│  └─────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────┘
```

### 4.2 Resource Types

| Resource | Cleanup Action | Priority |
|----------|----------------|----------|
| DB Connection | Close connection | High |
| Temp File | Delete file | High |
| File Handle | Close handle | High |
| DataFrame | Delete reference | Medium |
| Network Socket | Close socket | High |
| Thread Pool | Shutdown executor | Medium |

### 4.3 Core Components

#### 4.3.1 Cleanup Registry

```python
# src/quivra/cleanup/registry.py

from dataclasses import dataclass, field
from typing import Callable, Any, Optional, List
from contextlib import contextmanager
from enum import IntEnum
import threading
import atexit
import logging
import weakref

logger = logging.getLogger(__name__)

class CleanupPriority(IntEnum):
    """Cleanup priority (lower = first)."""
    CRITICAL = 0    # DB connections, locks
    HIGH = 10       # File handles
    NORMAL = 50     # Temp files
    LOW = 100       # Memory, caches

@dataclass
class CleanupEntry:
    """A registered cleanup action."""
    resource_id: str
    resource_type: str
    cleanup_fn: Callable[[], None]
    priority: CleanupPriority = CleanupPriority.NORMAL
    resource_ref: Optional[weakref.ref] = None

class CleanupRegistry:
    """Central registry for resource cleanup."""
    
    _instance: Optional["CleanupRegistry"] = None
    _lock = threading.Lock()
    
    def __init__(self):
        self._entries: List[CleanupEntry] = []
        self._lock = threading.Lock()
        self._cleaned = False
        atexit.register(self.cleanup_all)
    
    @classmethod
    def get_instance(cls) -> "CleanupRegistry":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance
    
    def register(
        self,
        resource_id: str,
        resource_type: str,
        cleanup_fn: Callable[[], None],
        priority: CleanupPriority = CleanupPriority.NORMAL,
        resource: Any = None
    ) -> str:
        """Register a resource for cleanup."""
        with self._lock:
            entry = CleanupEntry(
                resource_id=resource_id,
                resource_type=resource_type,
                cleanup_fn=cleanup_fn,
                priority=priority,
                resource_ref=weakref.ref(resource) if resource else None
            )
            self._entries.append(entry)
            logger.debug(f"Registered cleanup: {resource_type}:{resource_id}")
            return resource_id
    
    def unregister(self, resource_id: str):
        """Unregister a resource (already cleaned up)."""
        with self._lock:
            self._entries = [e for e in self._entries if e.resource_id != resource_id]
            logger.debug(f"Unregistered cleanup: {resource_id}")
    
    def cleanup_all(self):
        """Execute all cleanup actions in priority order."""
        if self._cleaned:
            return
        
        with self._lock:
            self._cleaned = True
            
            # Sort by priority
            sorted_entries = sorted(self._entries, key=lambda e: e.priority)
            
            for entry in sorted_entries:
                try:
                    # Skip if resource already garbage collected
                    if entry.resource_ref and entry.resource_ref() is None:
                        logger.debug(f"Skipping GC'd resource: {entry.resource_id}")
                        continue
                    
                    logger.info(f"Cleaning up {entry.resource_type}:{entry.resource_id}")
                    entry.cleanup_fn()
                except Exception as e:
                    logger.error(f"Cleanup failed for {entry.resource_id}: {e}")
            
            self._entries.clear()
    
    def get_registered(self) -> List[dict]:
        """Get list of registered resources (for debugging)."""
        with self._lock:
            return [
                {
                    "id": e.resource_id,
                    "type": e.resource_type,
                    "priority": e.priority.name
                }
                for e in self._entries
            ]
```

#### 4.3.2 Managed Resources

```python
# src/quivra/cleanup/resources.py

from abc import ABC, abstractmethod
from typing import Optional, IO, Any
from pathlib import Path
import tempfile
import uuid

class ManagedResource(ABC):
    """Base class for managed resources."""
    
    def __init__(self, resource_type: str):
        self.resource_id = str(uuid.uuid4())[:8]
        self.resource_type = resource_type
        self._registry = CleanupRegistry.get_instance()
    
    @abstractmethod
    def cleanup(self):
        """Perform cleanup."""
        pass
    
    def __enter__(self):
        self._registry.register(
            self.resource_id,
            self.resource_type,
            self.cleanup,
            resource=self
        )
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        self.cleanup()
        self._registry.unregister(self.resource_id)
        return False


class ManagedTempFile(ManagedResource):
    """Managed temporary file with guaranteed cleanup."""
    
    def __init__(self, suffix: str = "", prefix: str = "quivra_"):
        super().__init__("temp_file")
        self._file = tempfile.NamedTemporaryFile(
            suffix=suffix,
            prefix=prefix,
            delete=False
        )
        self.path = Path(self._file.name)
    
    def cleanup(self):
        try:
            self._file.close()
        except:
            pass
        try:
            if self.path.exists():
                self.path.unlink()
        except:
            pass
    
    def write(self, data: bytes):
        self._file.write(data)
        self._file.flush()
    
    def read(self) -> bytes:
        self._file.seek(0)
        return self._file.read()


class ManagedFileHandle(ManagedResource):
    """Managed file handle with guaranteed cleanup."""
    
    def __init__(self, path: Path, mode: str = "r"):
        super().__init__("file_handle")
        self._handle: IO = open(path, mode)
        self.path = path
    
    def cleanup(self):
        try:
            self._handle.close()
        except:
            pass
    
    @property
    def handle(self) -> IO:
        return self._handle


class ManagedDBConnection(ManagedResource):
    """Managed database connection with guaranteed cleanup."""
    
    def __init__(self, connection: Any, connection_name: str = "default"):
        super().__init__("db_connection")
        self._connection = connection
        self._name = connection_name
    
    def cleanup(self):
        try:
            self._connection.close()
        except:
            pass
    
    @property
    def connection(self) -> Any:
        return self._connection


class ManagedDataFrame(ManagedResource):
    """Managed DataFrame reference for memory cleanup."""
    
    def __init__(self, df: Any, name: str = "unnamed"):
        super().__init__("dataframe")
        self._df = df
        self._name = name
    
    def cleanup(self):
        # Clear reference to allow GC
        self._df = None
    
    @property
    def df(self) -> Any:
        return self._df
```

#### 4.3.3 Cleanup Context Manager

```python
# src/quivra/cleanup/context.py

from contextlib import contextmanager
from typing import List, Optional
import logging

logger = logging.getLogger(__name__)

@contextmanager
def cleanup_scope(name: str = "default"):
    """Context manager for scoped cleanup.
    
    Resources registered within this scope are cleaned up
    when the scope exits, even on exception.
    
    Usage:
        with cleanup_scope("processing"):
            temp = ManagedTempFile()
            # temp is auto-cleaned on scope exit
    """
    scope_resources: List[str] = []
    registry = CleanupRegistry.get_instance()
    
    # Track resources registered in this scope
    original_register = registry.register
    
    def scoped_register(*args, **kwargs):
        resource_id = original_register(*args, **kwargs)
        scope_resources.append(resource_id)
        return resource_id
    
    registry.register = scoped_register
    
    try:
        logger.debug(f"Entering cleanup scope: {name}")
        yield
    finally:
        logger.debug(f"Exiting cleanup scope: {name}, cleaning {len(scope_resources)} resources")
        registry.register = original_register
        
        # Cleanup scope resources
        for resource_id in reversed(scope_resources):
            for entry in registry._entries:
                if entry.resource_id == resource_id:
                    try:
                        entry.cleanup_fn()
                    except Exception as e:
                        logger.error(f"Scope cleanup failed: {resource_id}: {e}")
                    registry.unregister(resource_id)
                    break


def ensure_cleanup(func):
    """Decorator to ensure cleanup on function exit."""
    from functools import wraps
    
    @wraps(func)
    def wrapper(*args, **kwargs):
        with cleanup_scope(func.__name__):
            return func(*args, **kwargs)
    
    return wrapper
```

#### 4.3.4 Signal Integration

```python
# src/quivra/cleanup/signals.py

import signal
import sys
import logging

logger = logging.getLogger(__name__)

def setup_cleanup_signals():
    """Register cleanup handlers for signals."""
    registry = CleanupRegistry.get_instance()
    
    def signal_handler(signum, frame):
        sig_name = signal.Signals(signum).name
        logger.warning(f"Received {sig_name}, cleaning up...")
        registry.cleanup_all()
        sys.exit(128 + signum)
    
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    # SIGHUP for config reload (Unix)
    if hasattr(signal, 'SIGHUP'):
        signal.signal(signal.SIGHUP, signal_handler)
```

### 4.4 Usage Examples

```python
# Example: Loading data with cleanup guarantees

def load_and_process(source_config):
    with cleanup_scope("data_processing"):
        # Create managed temp file
        with ManagedTempFile(suffix=".parquet") as temp:
            # Download data to temp file
            download_to_file(source_config.url, temp.path)
            
            # Load into DataFrame
            df = pl.read_parquet(temp.path)
        
        # temp file is cleaned up here, even on exception
        
        # Create managed DB connection
        with ManagedDBConnection(connect_db(source_config)) as conn:
            result = conn.connection.execute("SELECT ...")
        
        # connection is closed here
        
        return result

# Example: Decorator usage
@ensure_cleanup
def process_view(view_config):
    temp = ManagedTempFile()  # Auto-registered to scope
    # ... processing ...
    # temp auto-cleaned when function exits
```

### 4.5 CLI Integration

```bash
# Enable cleanup logging
quivra run config.yaml --verbose  # Shows cleanup actions

# Debug registered resources
quivra debug --show-resources  # Lists registered cleanup resources
```

## 5. Implementation Plan

### Phase 1: Core Registry (Should)
1. Implement CleanupRegistry singleton
2. Implement CleanupEntry dataclass
3. Implement CleanupPriority enum
4. Add atexit registration

### Phase 2: Managed Resources (Should)
5. Implement ManagedResource base class
6. Implement ManagedTempFile
7. Implement ManagedFileHandle
8. Implement ManagedDBConnection

### Phase 3: Context Managers (Should)
9. Implement cleanup_scope context manager
10. Implement @ensure_cleanup decorator

### Phase 4: Integration (Should)
11. Integrate with signal handling
12. Update data loaders to use managed resources
13. Add cleanup logging

## 6. Testing Strategy

### Unit Tests
- Test registry add/remove
- Test priority ordering
- Test cleanup on exception

### Integration Tests
- Verify temp file cleanup
- Verify connection cleanup
- Test signal handling cleanup

---

## Tasks

| ID | Task | Complexity | Priority |
|----|------|------------|----------|
| 17.18.1 | Implement CleanupPriority enum | Low | Should |
| 17.18.2 | Implement CleanupEntry dataclass | Low | Should |
| 17.18.3 | Implement CleanupRegistry singleton | Medium | Should |
| 17.18.4 | Add atexit registration for cleanup | Low | Should |
| 17.18.5 | Implement ManagedResource base class | Medium | Should |
| 17.18.6 | Implement ManagedTempFile | Medium | Should |
| 17.18.7 | Implement ManagedFileHandle | Low | Should |
| 17.18.8 | Implement ManagedDBConnection | Medium | Should |
| 17.18.9 | Implement ManagedDataFrame | Low | Should |
| 17.18.10 | Implement cleanup_scope context manager | Medium | Should |
| 17.18.11 | Implement @ensure_cleanup decorator | Low | Should |
| 17.18.12 | Integrate cleanup with signal handlers | Medium | Should |
| 17.18.13 | Update data loaders to use managed resources | High | Should |
| 17.18.14 | Add cleanup action logging | Low | Should |
| 17.18.15 | Write unit tests for cleanup registry | Medium | Should |
| 17.18.16 | Write integration tests for resource cleanup | Medium | Should |
| 17.18.17 | Document resource cleanup patterns | Low | Should |
