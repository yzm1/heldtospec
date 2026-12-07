import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from ..errors import ConfigError

if TYPE_CHECKING:
    # A forward reference, which is what the comment that used to sit here
    # wondered about. Its stated reason for not doing it - "api.py imports
    # cli.main, which imports evaluator, which imports config" - is not true:
    # `api.py` imports `.config`, `.errors`, `.evaluator`, `.log` and
    # `.metric_loader`, and nothing from `cli`. Adding a *real* runtime import
    # of ValidationResult here and importing `heldtospec.output` raises nothing.
    # The guard is kept anyway because a type-only import cannot ever create a
    # cycle, so there is no reason to spend one.
    from ..api import ValidationResult


@runtime_checkable
class OutputTarget(Protocol):
    """Protocol for output plugins.

    ``runtime_checkable`` allows ``isinstance(x, OutputTarget)``, which checks
    only that a ``write`` attribute exists - not its signature, and not that
    calling it does anything sensible. Nothing in heldtospec relies on that today;
    plugins are looked up by name in ``output_registry``.
    """

    def write(self, result: "ValidationResult", config: dict[str, Any]) -> None:
        """
        Write validation results to the target.

        Args:
            result: The ValidationResult object (from heldtospec.api).
            config: Configuration dictionary specific to this output target.
        """
        ...


def resolve_file_mode(config: dict[str, Any]) -> int | None:
    """Read an output entry's ``file_mode``, or None to follow the umask.

    Results are written 0644 by default, which is what the process umask
    gives and what nearly every tool does. That is the right default -- a
    report a CI job has to hand to another user is the common case -- but it
    is the wrong one for a violation list, which quotes the offending values
    straight out of the data. On a shared machine those rows are readable by
    every account on it.

    So it stays opt-in, and this is the opt-in::

        outputs:
          - type: json
            path: results.json
            file_mode: "0600"

    Accepts an octal string (``"0600"``, ``"600"``) or an int already in
    octal form. Anything else raises rather than silently writing a file with
    permissions the author did not ask for -- a security option that fails
    open is worse than no option, because it is trusted.
    """
    raw = config.get("file_mode")
    if raw is None:
        return None
    if isinstance(raw, bool):  # bool is an int subclass; never a file mode
        raise ConfigError(f"Invalid file_mode {raw!r}: expected an octal string")
    if isinstance(raw, int):
        mode = raw
    elif isinstance(raw, str):
        text = raw.strip()
        try:
            mode = int(text, 8)
        except ValueError:
            raise ConfigError(
                f"Invalid file_mode {raw!r}: expected an octal string such as '0600'"
            ) from None
    else:
        raise ConfigError(
            f"Invalid file_mode {raw!r}: expected an octal string such as '0600'"
        )
    if not 0 <= mode <= 0o7777:
        raise ConfigError(f"Invalid file_mode {raw!r}: outside 0o0000-0o7777")
    if sys.platform == "win32":
        # Windows maps chmod onto the read-only flag and nothing else, so
        # "0600" would leave the file readable by every account that can read
        # the directory: the fail-open this function exists to refuse.
        raise ConfigError(
            f"file_mode {raw!r} cannot be applied on Windows, where file "
            "permissions are set with ACLs, not a mode. Remove file_mode and "
            "restrict the output directory instead."
        )
    return mode


def create_with_mode(path: Path, mode: int | None) -> None:
    """Create or re-permission ``path`` before anything is written into it.

    Applying the mode afterwards would leave a window in which the content is
    on disk under the umask's permissions, which for the case this option
    exists for is the whole of the exposure. Creating the file first, empty
    and already restricted, closes that window: every writer below opens an
    existing file, and opening one does not change its mode.

    An existing file keeps whatever permissions it already had, so it is
    chmod-ed too -- otherwise a second run over yesterday's world-readable
    results would quietly leave them world-readable.
    """
    if mode is None:
        return
    fd = os.open(path, os.O_CREAT | os.O_WRONLY, mode)
    os.close(fd)
    os.chmod(path, mode)
