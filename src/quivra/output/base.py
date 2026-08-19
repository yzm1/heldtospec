from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

if TYPE_CHECKING:
    # A forward reference, which is what the comment that used to sit here
    # wondered about. Its stated reason for not doing it - "api.py imports
    # cli.main, which imports evaluator, which imports config" - is not true:
    # `api.py` imports `.config`, `.errors`, `.evaluator`, `.log` and
    # `.metric_loader`, and nothing from `cli`. Adding a *real* runtime import
    # of ValidationResult here and importing `quivra.output` raises nothing.
    # The guard is kept anyway because a type-only import cannot ever create a
    # cycle, so there is no reason to spend one.
    from ..api import ValidationResult


@runtime_checkable
class OutputTarget(Protocol):
    """Protocol for output plugins.

    ``runtime_checkable`` allows ``isinstance(x, OutputTarget)``, which checks
    only that a ``write`` attribute exists - not its signature, and not that
    calling it does anything sensible. Nothing in quivra relies on that today;
    plugins are looked up by name in ``output_registry``.
    """

    def write(self, result: "ValidationResult", config: dict[str, Any]) -> None:
        """
        Write validation results to the target.

        Args:
            result: The ValidationResult object (from quivra.api).
            config: Configuration dictionary specific to this output target.
        """
        ...
