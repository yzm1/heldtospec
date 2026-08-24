# src/quivra/cli/progress_adapter.py
"""Rich progress bar adapter for CLI commands.

This module provides an adapter that bridges the library's ProgressCallback
protocol to Rich's progress display. This allows CLI commands to show
beautiful progress bars while the library remains dependency-free.

Example usage:
    from rich.progress import Progress
    from quivra.cli.progress_adapter import RichProgressAdapter

    with Progress() as progress:
        adapter = RichProgressAdapter(progress, "Processing files")
        process_data(df, on_progress=adapter.callback)
"""

from typing import TYPE_CHECKING, Optional

from rich.markup import escape

from ..progress import ProgressCallback, ProgressInfo

if TYPE_CHECKING:
    from rich.progress import Progress, TaskID


class RichProgressAdapter:
    """Adapter that converts ProgressCallback calls to Rich progress updates.

    This adapter wraps a Rich Progress instance and provides a callback
    that can be passed to library functions expecting a ProgressCallback.

    Attributes:
        progress: The Rich Progress instance to update.
        task_id: The Rich task ID for this operation.
        description: Description shown in the progress bar.
    """

    def __init__(
        self,
        progress: "Progress",  # type: ignore[name-defined]
        description: str = "Processing",
        *,
        total: int | None = None,
    ) -> None:
        """Initialize the adapter.

        Args:
            progress: A Rich Progress instance (must be active/started).
            description: Description to show in the progress bar.
            total: Optional known total for the progress bar.
        """
        # Import Rich here to keep it optional for library users.
        try:
            import rich.progress  # noqa: F401  - availability check only
        except ImportError as e:
            raise ImportError(
                "Rich is required for progress display. "
                "Install it with: pip install rich"
            ) from e

        self.progress = progress
        self.description = description
        self._total = total
        self._task_id: TaskID | None = None
        self._created = False

    def _ensure_task(self, total: int) -> None:
        """Create the Rich task if not already created."""
        if self._created:
            return

        # Use provided total or unknown (None for indeterminate)
        display_total = (
            self._total if self._total is not None else (total if total > 0 else None)
        )
        # Escaped, not raw. Rich renders a task description as markup, and the
        # obvious description for this adapter is a filename or dataset name -
        # so `Profiling a[/b]c.csv` raised MarkupError and
        # `Loading [red]data[/red]` was silently mangled. Nothing wires this
        # adapter up yet (see the audit note), so this is pre-emptive rather
        # than a live fix - but it is the seventh time this pattern has
        # appeared, and it costs one call. `Text` does not work here: the
        # default progress column formats the description into a markup
        # string, so a Text object is simply stringified.
        self._task_id = self.progress.add_task(
            escape(self.description), total=display_total
        )
        self._created = True

    def callback(self, current: int, total: int) -> None:
        """Progress callback compatible with ProgressCallback protocol.

        Args:
            current: Current progress value.
            total: Total expected value (-1 if unknown).
        """
        self._ensure_task(total)

        if self._task_id is not None:
            # Update progress
            if total > 0:
                self.progress.update(self._task_id, completed=current, total=total)
            else:
                # Unknown total - just update completed count
                self.progress.update(self._task_id, completed=current)

    def get_callback(self) -> ProgressCallback:
        """Get the callback function for passing to library functions.

        Returns:
            A callable that conforms to ProgressCallback protocol.
        """
        return self.callback

    def __repr__(self) -> str:
        return f"RichProgressAdapter(description={self.description!r})"


class SimpleProgressPrinter:
    """A simple text-based progress printer for non-interactive environments.

    This provides a basic progress output without requiring Rich,
    useful for CI environments or when Rich is not available.
    """

    def __init__(
        self,
        description: str = "Processing",
        *,
        print_every: int = 10,
    ) -> None:
        """Initialize the printer.

        Args:
            description: Description prefix for progress messages.
            print_every: Print progress every N items.
        """
        self.description = description
        self.print_every = print_every
        self._last_printed = 0

    def callback(self, current: int, total: int) -> None:
        """Progress callback that prints to stdout.

        Args:
            current: Current progress value.
            total: Total expected value (-1 if unknown).
        """
        if current - self._last_printed >= self.print_every or current == total:
            if total > 0:
                pct = (current / total) * 100
                print(f"{self.description}: {current}/{total} ({pct:.1f}%)")
            else:
                print(f"{self.description}: {current} items processed")
            self._last_printed = current

    def get_callback(self) -> ProgressCallback:
        """Get the callback function.

        Returns:
            A callable that conforms to ProgressCallback protocol.
        """
        return self.callback

    def __repr__(self) -> str:
        return f"SimpleProgressPrinter(description={self.description!r})"
