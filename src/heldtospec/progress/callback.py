# src/heldtospec/progress/callback.py
"""Progress callback protocol definitions.

This module defines the protocols for progress reporting in library functions.
The design follows the library-first philosophy: the library emits progress
events through simple callable interfaces; the CLI or application layer
provides the actual rendering implementation.
"""

from dataclasses import dataclass, field
from typing import Any, Callable, Protocol, runtime_checkable

# Simple callback: (current, total) -> None
# This is the basic progress callback - just reports count progress
ProgressCallback = Callable[[int, int], None]
"""Type alias for a simple progress callback.

Args:
    current: The current progress count (0 to total).
    total: The total number of items to process.

Example:
    def my_callback(current: int, total: int) -> None:
        print(f"{current}/{total}")
"""


@dataclass
class ProgressInfo:
    """Detailed information about an operation's progress.

    This class provides richer progress information than the simple
    (current, total) callback, including:
    - Operation name/description
    - Current and total counts
    - Optional details like file names, metric names, etc.
    - Status information

    Use this with DetailedProgressCallback when you need more than
    just counts.
    """

    operation: str
    """Name or description of the current operation (e.g., 'Loading files')."""

    current: int
    """Current progress count (0 to total)."""

    total: int
    """Total number of items to process."""

    message: str = ""
    """Optional message describing current item (e.g., 'Loading config.yaml')."""

    details: dict[str, Any] = field(default_factory=dict)
    """Optional additional details about the progress."""

    @property
    def percentage(self) -> float:
        """Calculate progress as a percentage (0.0 to 100.0)."""
        if self.total <= 0:
            return 0.0
        return max(0.0, min(100.0, (self.current / self.total) * 100.0))

    @property
    def is_complete(self) -> bool:
        """Check if the operation is complete."""
        return self.current >= self.total


@runtime_checkable
class DetailedProgressCallback(Protocol):
    """Protocol for detailed progress reporting.

    This protocol allows for richer progress information than the simple
    ProgressCallback. Implementations can use the ProgressInfo to render
    more detailed progress displays.

    Example implementation:
        class RichProgressCallback:
            def __init__(self, progress: Progress):
                self.progress = progress
                self.tasks = {}

            def __call__(self, info: ProgressInfo) -> None:
                if info.operation not in self.tasks:
                    self.tasks[info.operation] = self.progress.add_task(
                        info.operation, total=info.total
                    )
                self.progress.update(
                    self.tasks[info.operation],
                    completed=info.current,
                    description=info.message or info.operation
                )
    """

    def __call__(self, info: ProgressInfo) -> None:
        """Report progress.

        Args:
            info: Detailed progress information.
        """
        ...


class NullProgressCallback:
    """A no-op progress callback for when progress reporting is disabled.

    This can be used as a default when no progress callback is provided,
    avoiding the need for None checks throughout the code.

    Example:
        def process(on_progress: ProgressCallback = NullProgressCallback()):
            for i in range(100):
                do_work(i)
                on_progress(i + 1, 100)  # No-op if NullProgressCallback
    """

    def __call__(self, current: int, total: int) -> None:
        """Do nothing - this is a null implementation."""
        pass

    def __repr__(self) -> str:
        return "NullProgressCallback()"
