"""Console entry point.

Importing the CLI takes over two seconds, and until that import finishes no
signal handler is installed. Ctrl-C inside that window therefore hit Python's
default disposition and printed a KeyboardInterrupt traceback -- around
seventeen frames, most of them inside `importlib._bootstrap_external`, which
reads as a crash in HeldToSpec rather than as the user's own keystroke.

Cancelling a *run* was already handled properly, exiting 9 with the pipeline
stopped. Only the startup window was unguarded, and it is the window a user is
most likely to interrupt: nothing has been printed yet, so the run looks
stalled.

`main` is the packaging entry point (see `[project.scripts]`) so that the
guard covers the CLI import for `heldtospec` as well as for `python -m heldtospec`.
The remaining unguarded window is `import heldtospec` itself, which the console
script performs before this module exists to guard anything.
"""

from __future__ import annotations

import sys

from ._streams import make_output_encodable

#: 128 + SIGINT, the shell's convention for "terminated by an interrupt". This
#: is not `ExitCode.CANCELLED` (9), which means a *run* was stopped part way:
#: here there is no run yet, and reporting one would be a lie. It matches what
#: the signal handler already returns when a second Ctrl-C forces a quit.
INTERRUPTED_EXIT_CODE = 130


def main() -> None:
    """Run the CLI, turning an interrupt during startup into a clean exit."""
    make_output_encodable()
    try:
        from .cli.main import main as _run

        _run()
    except KeyboardInterrupt:
        # `sys.exit` raises SystemExit, which derives from BaseException rather
        # than Exception, so a normal exit from `_run` passes straight through
        # this handler untouched.
        print("\nInterrupted.", file=sys.stderr)
        sys.exit(INTERRUPTED_EXIT_CODE)


if __name__ == "__main__":
    main()
