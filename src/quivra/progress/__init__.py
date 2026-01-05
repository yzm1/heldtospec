# src/quivra/progress/__init__.py
"""Progress reporting support for long-running operations.

This module provides a ProgressCallback protocol that library functions
can use to report progress. The calling code (e.g., CLI) is responsible
for providing an appropriate callback implementation.

Example usage (library code):
    def process_items(
        items: list,
        on_progress: ProgressCallback | None = None
    ):
        total = len(items)
        for i, item in enumerate(items):
            process(item)
            if on_progress:
                on_progress(i + 1, total)

Example usage (CLI code):
    from rich.progress import Progress

    with Progress() as progress:
        task = progress.add_task("Processing", total=100)
        
        def update_progress(current: int, total: int) -> None:
            progress.update(task, completed=current, total=total)
        
        process_items(items, on_progress=update_progress)
"""

from quivra.progress.callback import (
    ProgressCallback,
    ProgressInfo,
    DetailedProgressCallback,
    NullProgressCallback,
)

__all__ = [
    "ProgressCallback",
    "ProgressInfo",
    "DetailedProgressCallback",
    "NullProgressCallback",
]
