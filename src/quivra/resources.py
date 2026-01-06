import atexit
import heapq
import threading
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Callable, Dict, List, Optional
from abc import ABC, abstractmethod

from .log import logger


class CleanupPriority(IntEnum):
    """Priority levels for resource cleanup tasks."""

    LOW = 0       # e.g., removal of cache files, logs
    NORMAL = 10   # e.g., closing file handles
    HIGH = 20     # e.g., stopping background threads, closing network sockets
    CRITICAL = 30 # e.g., releasing locks, deleting PID files


@dataclass(order=True)
class CleanupEntry:
    """Represents a registered cleanup task."""
    
    priority: int
    callback: Callable[[], Any] = field(compare=False)
    name: str = field(compare=False)
    description: str | None = field(default=None, compare=False)
    
    def execute(self) -> None:
        """Executes the cleanup callback safely."""
        try:
            logger.debug(f"Executing cleanup task: {self.name}")
            self.callback()
        except Exception as e:
            logger.error(f"Cleanup task '{self.name}' failed: {e}", exc_info=True)


class CleanupRegistry:
    """
    Central registry for managing resource cleanup.
    Ensures resources are cleaned up on process exit.
    """
    
    _instance = None
    _lock = threading.RLock()
    
    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super(CleanupRegistry, cls).__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if getattr(self, "_initialized", False):
            return
            
        self._entries: Dict[str, CleanupEntry] = {}
        self._is_cleaning = False
        self._lock = threading.RLock() # Instance lock
        
        # Register atexit handler
        atexit.register(self.cleanup_all)
        
        self._initialized = True
        logger.debug("CleanupRegistry initialized.")

    def register(
        self, 
        name: str, 
        callback: Callable[[], Any], 
        priority: CleanupPriority | int = CleanupPriority.NORMAL,
        description: str | None = None
    ) -> None:
        """
        Register a resource for cleanup.
        
        Args:
            name: Unique identifier for the resource.
            callback: Function to call during cleanup/exit.
            priority: Priority level (higher runs earlier).
            description: Optional description for logging.
        """
        with self._lock:
            if self._is_cleaning:
                logger.warning(f"Cannot register '{name}' during cleanup phase.")
                return
                
            if name in self._entries:
                logger.warning(f"Cleanup task '{name}' already registered. Overwriting.")
                
            self._entries[name] = CleanupEntry(
                priority=int(priority),
                callback=callback,
                name=name,
                description=description
            )
            logger.debug(f"Registered cleanup task: {name} (priority={priority})")

    def unregister(self, name: str) -> None:
        """Unregister a cleanup task (e.g., if manually closed)."""
        with self._lock:
            if name in self._entries:
                del self._entries[name]
                logger.debug(f"Unregistered cleanup task: {name}")

    def cleanup_all(self) -> None:
        """
        Executes all registered cleanup tasks in order of priority (Highest First).
        """
        with self._lock:
            if self._is_cleaning:
                return
            self._is_cleaning = True
        
        entries = sorted(
            self._entries.values(), 
            key=lambda x: x.priority, 
            reverse=True
        )
        
        count = len(entries)
        if count > 0:
            logger.info(f"Starting cleanup of {count} resources...")
            
        for entry in entries:
            entry.execute()
            
        with self._lock:
             self._entries.clear()
             self._is_cleaning = False
             
        if count > 0:
            logger.info("Cleanup completed.")


# Global instance
registry = CleanupRegistry()


class ManagedResource(ABC):
    """
    Base class for resources that need guaranteed cleanup.
    Registers with CleanupRegistry on initialization and unregisters on cleanup.
    Supports context manager protocol.
    """
    
    def __init__(
        self, 
        name: str, 
        priority: CleanupPriority | int = CleanupPriority.NORMAL,
        description: str | None = None
    ):
        self.name = name
        self.priority = priority
        self.description = description
        self._registered = False
        # Auto-register on creation
        self._register()

    def _register(self) -> None:
        """Register the resource for cleanup."""
        if not self._registered:
            registry.register(
                self.name, 
                self.cleanup, 
                self.priority,
                self.description
            )
            self._registered = True

    def _unregister(self) -> None:
        """Unregister the resource (e.g., after successful manual cleanup)."""
        if self._registered:
            registry.unregister(self.name)
            self._registered = False

    @abstractmethod
    def cleanup(self) -> None:
        """
        Perform the actual resource cleanup. 
        Should be idempotent if possible.
        """
        pass

    def close(self) -> None:
        """Manual cleanup alias."""
        try:
            self.cleanup()
        finally:
            self._unregister()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

import os
import tempfile
import shutil

class ManagedTempFile(ManagedResource):
    """
    A temporary file that is automatically deleted on cleanup.
    """
    def __init__(
        self, 
        mode: str = 'w+b', 
        suffix: str | None = None,
        prefix: str | None = None,
        dir: str | None = None,
        delete: bool = True,
        priority: CleanupPriority = CleanupPriority.LOW
    ):
        # Create the file immediately
        self._file = tempfile.NamedTemporaryFile(
            mode=mode, 
            suffix=suffix, 
            prefix=prefix, 
            dir=dir, 
            delete=False # We handle deletion
        )
        self.name = self._file.name
        self.path = self._file.name
        self._should_delete = delete
        
        super().__init__(
            name=f"tempfile-{self.name}", 
            priority=priority,
            description=f"Temporary file: {self.name}"
        )

    def write(self, *args, **kwargs):
        return self._file.write(*args, **kwargs)

    def read(self, *args, **kwargs):
        return self._file.read(*args, **kwargs)

    def seek(self, *args, **kwargs):
        return self._file.seek(*args, **kwargs)
        
    def flush(self):
        return self._file.flush()

    def cleanup(self) -> None:
        """Close and remove the temporary file."""
        try:
            if not self._file.closed:
                self._file.close()
        except OSError as e:
            logger.warning(f"Error closing temp file {self.path}: {e}")

        if self._should_delete and os.path.exists(self.path):
            try:
                os.remove(self.path)
                logger.debug(f"Removed temporary file: {self.path}")
            except OSError as e:
                logger.warning(f"Error removing temp file {self.path}: {e}")

class ManagedTempDir(ManagedResource):
    """
    A temporary directory that is automatically removed on cleanup.
    """
    def __init__(
        self, 
        suffix: str | None = None, 
        prefix: str | None = None, 
        dir: str | None = None,
        priority: CleanupPriority = CleanupPriority.LOW
    ):
        self.path = tempfile.mkdtemp(suffix=suffix, prefix=prefix, dir=dir)
        super().__init__(
            name=f"tempdir-{self.path}", 
            priority=priority,
            description=f"Temporary directory: {self.path}"
        )

    def cleanup(self) -> None:
        if os.path.exists(self.path):
            try:
                shutil.rmtree(self.path)
                logger.debug(f"Removed temporary directory: {self.path}")
            except OSError as e:
                logger.warning(f"Error removing temp dir {self.path}: {e}")
