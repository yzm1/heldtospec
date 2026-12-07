"""Output streams that do not crash on characters their encoding lacks.

Kept free of heavy imports: `heldtospec.__main__` calls it before the CLI is
imported, and `heldtospec.cli.main.main` calls it for `python -m
heldtospec.cli.main` and in-process callers.
"""

from __future__ import annotations

import codecs
import sys


def make_output_encodable() -> None:
    """Replace what the output streams cannot hold instead of crashing on it.

    On Windows a pipe or a redirect gets the ANSI code page, usually cp1252.
    The first status line with a check mark raised UnicodeEncodeError, which
    the CLI reported as its own bug and exit 5: `heldtospec doctor > out.txt`
    and every Windows CI log failed that way. A real console is unaffected,
    since Python writes to it as UTF-16 and reports utf-8.

    The encoding itself is kept. A program reading the pipe decodes it with
    the same code page -- Python's `subprocess` with `text=True` does -- and
    switching to UTF-8 broke every such reader instead. Characters the code
    page lacks print as `?`. `PYTHONUTF8=1` gives UTF-8 output, as it does
    for any Python program.
    """
    for stream in (sys.stdout, sys.stderr):
        # A C locale uses surrogateescape, which only round-trips undecodable
        # bytes and fails on a check mark like strict does. An error handler
        # someone chose on purpose (PYTHONIOENCODING=cp1252:ignore) is kept.
        if not hasattr(stream, "reconfigure") or stream.errors not in (
            "strict",
            "surrogateescape",
        ):
            continue
        try:
            if codecs.lookup(stream.encoding).name == "utf-8":
                continue
        except (LookupError, TypeError):
            pass
        stream.reconfigure(errors="replace")
