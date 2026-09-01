"""Writing from a signal handler, without reentering a buffer.

A Python signal handler runs in the main thread between bytecodes, so it can
interrupt that same thread mid-write. `print(..., file=sys.stderr)` there
reenters a buffer that is already held and raises::

    RuntimeError: reentrant call inside <_io.BufferedWriter name='<stderr>'>

That is not theoretical. A second Ctrl-C landing while a run was inside
`logging`'s own `emit()` raised exactly that from the handler in
`cli/signals.py`, and the exception replaced the `sys.exit(130)` on the next
line: the documented forced-quit hatch silently did nothing and the process
exited 9 instead, about one run in fifteen under load.

`os.write` on the raw descriptor takes no Python-level lock and cannot
reenter. `logging` must not be called from a handler for the same reason --
its handlers acquire locks and write through buffered streams.

This lives in its own module because two handlers need it and they sit on
opposite sides of a layering boundary: `cli/signals.py` is CLI, and
`resources.py` is core, which must not import CLI. Copying four lines into
each is how this repository ended up with two JSON log formatters that
disagreed on every field name.
"""

import contextlib
import os

#: The raw stderr descriptor. A constant rather than `sys.stderr.fileno()`,
#: which is another Python-level call on an object that may be mid-write.
STDERR_FILENO = 2


def write_signal_safe(text: str) -> None:
    """Write to stderr in a way a signal handler may use.

    Failures are swallowed. A handler that raises while announcing itself is
    worse than one that stays quiet, and there is nowhere useful to report a
    failed write to.
    """
    with contextlib.suppress(Exception):  # stderr closed, full, or gone
        os.write(STDERR_FILENO, text.encode("utf-8", "replace"))
