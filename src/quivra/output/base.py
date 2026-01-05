from typing import Any, Protocol, runtime_checkable

# Use TYPE_CHECKING to avoid circular imports if necessary,
# but ValidationResult is in api.py which might import other things.
# For the protocol, we can use 'ValidationResult' as a forward reference or import it if safe.
# Since api.py imports cli.main, which imports evaluator, which imports config...
# It might be safer to use Any or a string forward reference for now to avoid circular deps,
# or define a separate interface for the result object if needed.
# However, for type hinting in a Protocol, we can use string forward reference.


@runtime_checkable
class OutputTarget(Protocol):
    """Protocol for output plugins."""

    def write(self, result: Any, config: dict[str, Any]) -> None:
        """
        Write validation results to the target.

        Args:
            result: The ValidationResult object (from quivra.api).
            config: Configuration dictionary specific to this output target.
        """
        ...
