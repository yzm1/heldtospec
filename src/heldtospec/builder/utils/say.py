"""Styled builder messages that print without a console.

`questionary.print` goes through prompt_toolkit, which needs a real Windows
console even to print. Every builder message -- including the error for a
config that failed to load -- raised NoConsoleScreenBufferError when output
went to a pipe or a terminal emulator such as mintty. Rich prints anywhere.
"""

from rich.console import Console

_console = Console()


def say(text: str, style: str = "") -> None:
    """Print `text` in a questionary-style colour such as ``fg:red``."""
    colour = style.removeprefix("fg:")
    _console.print(
        text,
        style={"grey": "grey50"}.get(colour, colour) or None,
        markup=False,
        highlight=False,
    )
