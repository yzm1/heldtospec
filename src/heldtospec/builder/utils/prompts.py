"""questionary, with a `print` that works without a Windows console.

The builder modules import this as `questionary`, so their calls and the tests
that substitute a scripted `questionary` stay as they were. Only `print` is
replaced; the prompts are questionary's own and still need a console.
"""

from questionary import checkbox, confirm, path, select, text  # type: ignore

from .say import say as print  # noqa: A001 - stands in for questionary.print

__all__ = ["checkbox", "confirm", "path", "print", "select", "text"]
