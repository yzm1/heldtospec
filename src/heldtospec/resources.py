import atexit
import contextlib
import os
import shutil
import signal
import sys
import tempfile
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Callable, Generator, TypeVar

import fsspec

from .log import logger
from .signal_safety import write_signal_safe


def get_current_memory_usage() -> int:
    """Return the process's resident set size in bytes, or 0 if unreadable.

    Sources, in order:

    1. `/proc/self/status` (Linux): current RSS.
    2. psutil, when installed (`heldtospec[memory]`): current RSS on every
       platform.
    3. `resource.getrusage`: *peak* RSS, in kilobytes on Linux but bytes on
       macOS. Multiplying the macOS figure by 1024 reported a 500 MB process
       as half a terabyte, and a peak cannot fall, so per-task deltas read 0.
    """
    for source in (_rss_from_proc, _rss_from_psutil, _peak_rss_from_getrusage):
        reading = source()
        if reading is not None:
            return reading
    return 0


def _rss_from_proc() -> int | None:
    try:
        if os.path.exists("/proc/self/status"):
            with open("/proc/self/status") as f:
                for line in f:
                    if line.startswith("VmRSS:"):
                        # Format: VmRSS:    1234 kB
                        parts = line.split()
                        if len(parts) >= 2:
                            return int(parts[1]) * 1024
    except Exception:
        pass
    return None


def _rss_from_psutil() -> int | None:
    try:
        import psutil
    except ImportError:
        return None
    try:
        return int(psutil.Process().memory_info().rss)
    except Exception as e:  # psutil.Error, or a sandbox that hides the process
        logger.debug(f"psutil could not read memory usage: {e}")
        return None


def _peak_rss_from_getrusage() -> int | None:
    try:
        import resource
    except ImportError as e:  # Windows
        logger.debug(f"Failed to get memory usage: {e}")
        return None
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024


def force_memory_reclaim() -> int:
    """
    Forces garbage collection to reclaim memory from released objects.
    Returns the number of unreachable objects found.
    """
    import gc

    n = gc.collect()
    logger.debug(f"Memory reclaim: {n} objects collected.")
    return n


class CleanupPriority(IntEnum):
    """Priority levels for resource cleanup tasks."""

    LOW = 0  # e.g., removal of cache files, logs
    NORMAL = 10  # e.g., closing file handles
    HIGH = 20  # e.g., stopping background threads, closing network sockets
    CRITICAL = 30  # e.g., releasing locks, deleting PID files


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
            logger.debug("Executing cleanup task: %s", self.name)
            self.callback()
        except Exception as e:
            logger.error("Cleanup task '%s' failed: %s", self.name, e, exc_info=True)


class CleanupRegistry:
    """
    Central registry for managing resource cleanup.
    Ensures resources are cleaned up on process exit.
    Supports scoping for localised cleanup.
    """

    _instance: "CleanupRegistry | None" = None
    _lock = threading.RLock()
    _initialized: bool
    _is_cleaning: bool
    _signal_handlers_installed: bool

    def __new__(cls) -> "CleanupRegistry":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self) -> None:
        if getattr(self, "_initialized", False):
            return

        # Scope storage.
        #
        # `_scopes` was a single global LIFO stack shared by every thread, so
        # two threads whose scopes overlapped popped each other's: thread A
        # exiting cleaned thread B's resources while B was still using them,
        # and B's exit then cleaned A's. Verified by interleaving two threads
        # so their scopes closed out of order.
        #
        # The root scope stays global - `register()` outside any scope, plus
        # atexit and signal cleanup, all rely on it. Only the *nested* scope
        # stack is per-thread, which matches what a scope means: a bracket
        # around one execution context.
        self._root_scope: dict[str, CleanupEntry] = {}
        self._thread_local = threading.local()
        # Every live thread stack, so cleanup_all can still reach them all.
        self._live_stacks: list[list[dict[str, CleanupEntry]]] = []
        self._is_cleaning = False
        self._lock = threading.RLock()  # Instance lock
        self._signal_handlers_installed = False

        # Register atexit handler
        atexit.register(self.cleanup_all)

        self._initialized = True
        logger.debug("CleanupRegistry initialized.")

    @property
    def _thread_stack(self) -> list[dict[str, CleanupEntry]]:
        """The calling thread's stack of nested scopes (never the root)."""
        stack = getattr(self._thread_local, "stack", None)
        if stack is None:
            stack = []
            self._thread_local.stack = stack
            with self._lock:
                self._live_stacks.append(stack)
        return stack

    @property
    def _current_scope(self) -> dict[str, CleanupEntry]:
        stack = self._thread_stack
        return stack[-1] if stack else self._root_scope

    @property
    def _scopes(self) -> list[dict[str, CleanupEntry]]:
        """All scopes visible to this thread, root first.

        Retained because tests and callers reach for it directly.
        """
        return [self._root_scope, *self._thread_stack]

    @_scopes.setter
    def _scopes(self, value: list[dict[str, CleanupEntry]]) -> None:
        """Reset scope state. Used by tests to get a clean registry.

        Accepts the old list-of-scopes shape: the first element becomes the
        root and any remainder becomes this thread's nested stack.
        """
        with self._lock:
            self._root_scope = dict(value[0]) if value else {}
            for stack in self._live_stacks:
                stack.clear()
            self._thread_local.stack = list(value[1:]) if len(value) > 1 else []
            if self._thread_local.stack not in self._live_stacks:
                self._live_stacks.append(self._thread_local.stack)

    def register(
        self,
        name: str,
        callback: Callable[[], Any],
        priority: CleanupPriority | int = CleanupPriority.NORMAL,
        description: str | None = None,
    ) -> None:
        """
        Register a resource for cleanup in the current scope.
        """
        with self._lock:
            if self._is_cleaning:
                logger.warning("Cannot register '%s' during cleanup phase.", name)
                return

            current = self._current_scope
            if name in current:
                logger.warning(
                    "Cleanup task '%s' already registered in current scope. Overwriting.",
                    name,
                )

            current[name] = CleanupEntry(
                priority=int(priority),
                callback=callback,
                name=name,
                description=description,
            )
            logger.debug("Registered cleanup task: %s (priority=%s)", name, priority)

    def unregister(self, name: str) -> None:
        """Unregister a cleanup task from the current scope."""
        with self._lock:
            current = self._current_scope
            if name in current:
                del current[name]
                logger.debug("Unregistered cleanup task: %s", name)
            else:
                logger.debug(
                    "Cleanup task '%s' not found in current scope, ignoring unregister",
                    name,
                )

    def cleanup_all(self, *args: Any) -> None:
        """
        Executes ALL registered cleanup tasks across ALL scopes.
        Used for atexit and signal handlers.
        """
        with self._lock:
            if self._is_cleaning:
                return
            self._is_cleaning = True

        all_entries: list[CleanupEntry] = []
        with self._lock:
            # Root plus every live thread's scopes - atexit and signal cleanup
            # must reach resources owned by threads other than this one.
            all_entries.extend(self._root_scope.values())
            for stack in self._live_stacks:
                for scope in stack:
                    all_entries.extend(scope.values())

        # Importing HeldToSpec creates the singleton and registers this method with
        # ``atexit``.  Most short-lived commands (notably ``--help`` and
        # ``--version``) never acquire a managed resource, so logging an empty
        # cleanup phase only pollutes their script-friendly output.
        if not all_entries:
            with self._lock:
                self._is_cleaning = False
            return

        logger.info("Starting global resource cleanup...")

        # Sort by priority descending
        entries = sorted(all_entries, key=lambda x: x.priority, reverse=True)

        count = len(entries)
        if count > 0:
            logger.info("Cleaning up %d resources...", count)

        for entry in entries:
            entry.execute()

        with self._lock:
            self._root_scope = {}
            for stack in self._live_stacks:
                stack.clear()
            self._is_cleaning = False

        logger.info("Global cleanup completed.")

    @contextlib.contextmanager
    def cleanup_scope(self) -> Generator[None, None, None]:
        """
        Context manager that creates a new cleanup scope.
        Resources registered inside are cleaned up when the context exits.
        """
        self._thread_stack.append({})
        logger.debug("Entered new cleanup scope.")

        try:
            yield
        finally:
            self._cleanup_scope_entries()

    def _cleanup_scope_entries(self) -> None:
        """Clean up the top scope."""
        entries_to_run = []
        stack = self._thread_stack
        with self._lock:
            if not stack:
                # No nested scope open on this thread; never pop the root.
                return
            scope = stack.pop()
            entries_to_run = list(scope.values())
            logger.debug(
                "Exiting cleanup scope. Cleaning %d resources.", len(entries_to_run)
            )

        # Sort scope entries by priority
        entries_to_run.sort(key=lambda x: x.priority, reverse=True)

        for entry in entries_to_run:
            entry.execute()

    def install_signal_handlers(self) -> None:
        """
        Install handlers for SIGINT and SIGTERM to trigger cleanup.
        """
        if self._signal_handlers_installed:
            return

        def _handler(signum: int, frame: Any) -> None:
            # Cleanup first, and no `logging` from here. A signal handler runs
            # in the main thread between bytecodes, so it can interrupt that
            # thread mid-write; `logging` acquires locks and writes through a
            # buffered stream, and reentering one raises
            # "reentrant call inside <_io.BufferedWriter>". Announcing before
            # acting meant a signal arriving during any log write skipped
            # `cleanup_all()` entirely -- the one thing this handler exists to
            # do. The same defect in `cli/signals.py` made a documented
            # Ctrl-C hatch silently do nothing about one run in fifteen.
            self.cleanup_all()
            write_signal_safe(f"Received signal {signum}. Cleanup complete.\n")
            # Restore default handler and re-raise (or exit with code)
            signal.signal(signum, signal.SIG_DFL)
            os.kill(os.getpid(), signum)

        try:
            signal.signal(signal.SIGINT, _handler)
            signal.signal(signal.SIGTERM, _handler)
            self._signal_handlers_installed = True
            logger.debug("Signal handlers installed for SIGINT/SIGTERM.")
        except ValueError:
            # Can fail if not in main thread
            logger.warning(
                "Could not install signal handlers (likely not in main thread)."
            )


# Global instance
cleanup_registry = CleanupRegistry()


# Decorator for function-scope cleanup
def ensure_cleanup(func: Callable[..., Any]) -> Callable[..., Any]:
    """Decorator to run the function within a cleanup_registry.cleanup_scope()."""

    def wrapper(*args: Any, **kwargs: Any) -> Any:
        with cleanup_registry.cleanup_scope():
            return func(*args, **kwargs)

    return wrapper


ManagedResourceT = TypeVar("ManagedResourceT", bound="ManagedResource")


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
        description: str | None = None,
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
            cleanup_registry.register(
                self.name, self.cleanup, self.priority, self.description
            )
            self._registered = True

    def _unregister(self) -> None:
        """Unregister the resource (e.g., after successful manual cleanup)."""
        if self._registered:
            cleanup_registry.unregister(self.name)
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

    def __enter__(self: ManagedResourceT) -> ManagedResourceT:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()


class ManagedTempFile(ManagedResource):
    """
    A temporary file that is automatically deleted on cleanup.
    """

    def __init__(
        self,
        mode: str = "w+b",
        suffix: str | None = None,
        prefix: str | None = None,
        dir: str | None = None,
        delete: bool = True,
        priority: CleanupPriority = CleanupPriority.LOW,
    ):
        # Create the file immediately
        self._file = tempfile.NamedTemporaryFile(  # noqa: SIM115
            mode=mode,
            suffix=suffix,
            prefix=prefix,
            dir=dir,
            delete=False,  # We handle deletion
        )
        self.name = self._file.name
        self.path = self._file.name
        self._should_delete = delete

        super().__init__(
            name=f"tempfile-{self.name}",
            priority=priority,
            description=f"Temporary file: {self.name}",
        )

    def write(self, *args: Any, **kwargs: Any) -> Any:
        return self._file.write(*args, **kwargs)

    def read(self, *args: Any, **kwargs: Any) -> Any:
        return self._file.read(*args, **kwargs)

    def seek(self, *args: Any, **kwargs: Any) -> Any:
        return self._file.seek(*args, **kwargs)

    def flush(self) -> None:
        return self._file.flush()

    def cleanup(self) -> None:
        """Close and remove the temporary file."""
        try:
            if not self._file.closed:
                self._file.close()
        except OSError as e:
            logger.warning("Error closing temp file %s: %s", self.path, e)

        if self._should_delete and os.path.exists(self.path):
            try:
                os.remove(self.path)
                logger.debug("Removed temporary file: %s", self.path)
            except OSError as e:
                logger.warning("Error removing temp file %s: %s", self.path, e)


class ManagedTempDir(ManagedResource):
    """
    A temporary directory that is automatically removed on cleanup.
    """

    def __init__(
        self,
        suffix: str | None = None,
        prefix: str | None = None,
        dir: str | None = None,
        priority: CleanupPriority = CleanupPriority.LOW,
    ):
        self.path = tempfile.mkdtemp(suffix=suffix, prefix=prefix, dir=dir)
        super().__init__(
            name=f"tempdir-{self.path}",
            priority=priority,
            description=f"Temporary directory: {self.path}",
        )

    def cleanup(self) -> None:
        if os.path.exists(self.path):
            try:
                shutil.rmtree(self.path)
                logger.debug("Removed temporary directory: %s", self.path)
            except OSError as e:
                logger.warning("Error removing temp dir %s: %s", self.path, e)


class ManagedFileHandle(ManagedResource):
    """
    Wraps a file opener to ensure it is closed on cleanup.
    """

    def __init__(
        self,
        file_path: str,
        mode: str = "r",
        priority: CleanupPriority = CleanupPriority.NORMAL,
        encoding: str | None = None,
    ):
        self.file_path = file_path
        self._file = open(file_path, mode, encoding=encoding)  # noqa: SIM115

        super().__init__(
            name=f"filehandle-{file_path}-{id(self)}",
            priority=priority,
            description=f"File handle: {file_path}",
        )

    def cleanup(self) -> None:
        if not self._file.closed:
            try:
                self._file.close()
                logger.debug("Closed file handle: %s", self.file_path)
            except Exception as e:
                logger.warning("Error closing file %s: %s", self.file_path, e)

    # Forwarding file methods
    def read(self, *args: Any, **kwargs: Any) -> Any:
        return self._file.read(*args, **kwargs)

    def write(self, *args: Any, **kwargs: Any) -> Any:
        return self._file.write(*args, **kwargs)

    def seek(self, *args: Any, **kwargs: Any) -> Any:
        return self._file.seek(*args, **kwargs)

    def tell(self, *args: Any, **kwargs: Any) -> Any:
        return self._file.tell(*args, **kwargs)

    def flush(self) -> None:
        return self._file.flush()

    def __iter__(self) -> Any:
        return iter(self._file)


class ManagedDBConnection(ManagedResource):
    """
    Wraps a database connection/engine to ensure it is disposed/closed.
    Supports objects with .close() or .dispose() methods.
    """

    def __init__(
        self,
        connection_obj: Any,
        name: str | None = None,
        priority: CleanupPriority = CleanupPriority.HIGH,
    ):
        self._conn = connection_obj
        safe_name = name or f"db-conn-{id(self)}"

        super().__init__(
            name=safe_name, priority=priority, description=f"DB Connection: {safe_name}"
        )

    def cleanup(self) -> None:
        # Try dispose (sqlalchemy engine) then close (dbapi)
        try:
            if hasattr(self._conn, "dispose"):
                self._conn.dispose()
                logger.debug("Disposed DB engine: %s", self.name)
            elif hasattr(self._conn, "close"):
                self._conn.close()
                logger.debug("Closed DB connection: %s", self.name)
            else:
                logger.warning(
                    "ManagedDBConnection %s has no close() or dispose()", self.name
                )
        except Exception as e:
            logger.warning("Error closing DB connection %s: %s", self.name, e)


class ManagedDataFrame(ManagedResource):
    """
    Wraps a DataFrame (Polars/Pandas) to allow explicit memory release.
    """

    def __init__(
        self,
        df: Any,
        name: str | None = None,
        priority: CleanupPriority = CleanupPriority.LOW,
    ):
        self._df = df
        safe_name = name or f"dataframe-{id(self)}"

        super().__init__(
            name=safe_name,
            priority=priority,
            description=f"Managed DataFrame: {safe_name}",
        )

    def cleanup(self) -> None:
        if self._df is not None:
            self._df = None
            import gc

            gc.collect()
            logger.debug("Released dataframe memory: %s", self.name)

    def __getattr__(self, name: str) -> Any:
        if self._df is None:
            raise RuntimeError(f"Accessing cleaned up DataFrame: {self.name}")
        return getattr(self._df, name)

    def __repr__(self) -> str:
        if self._df is None:
            return f"<ManagedDataFrame {self.name} (cleaned)>"
        return repr(self._df)


class ManagedFsspecFile(ManagedResource):
    """
    Wraps fsspec.open() usage to ensure the file handle is closed on cleanup.
    Suitable for use with remote files (S3, HTTP, etc.) or local files via fsspec.
    """

    def __init__(
        self,
        path: str,
        mode: str = "rb",
        priority: CleanupPriority = CleanupPriority.NORMAL,
        **kwargs: Any,
    ):
        self.path = path
        # fsspec.open() returns an OpenFile object which is a context manager.
        # When we enter it, we get the file-like object.
        self._open_file_ctx = fsspec.open(path, mode=mode, **kwargs)
        self._file = self._open_file_ctx.__enter__()

        super().__init__(
            name=f"fsspec-{path}-{id(self)}",
            priority=priority,
            description=f"Fsspec file handle: {path}",
        )

    def cleanup(self) -> None:
        # We manually entered the context, so we should manually exit it.
        # This will close the file object.
        try:
            self._open_file_ctx.__exit__(None, None, None)
            logger.debug("Closed fsspec file: %s", self.path)
        except Exception as e:
            logger.warning("Error closing fsspec file %s: %s", self.path, e)

    # Forwarding file methods
    def read(self, *args: Any, **kwargs: Any) -> Any:
        return self._file.read(*args, **kwargs)

    def write(self, *args: Any, **kwargs: Any) -> Any:
        return self._file.write(*args, **kwargs)

    def seek(self, *args: Any, **kwargs: Any) -> Any:
        return self._file.seek(*args, **kwargs)

    def tell(self, *args: Any, **kwargs: Any) -> Any:
        return self._file.tell(*args, **kwargs)

    def flush(self) -> None:
        self._file.flush()

    def __iter__(self) -> Any:
        return iter(self._file)
