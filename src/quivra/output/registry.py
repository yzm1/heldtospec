from typing import Any, Callable, Type

from ..log import logger
from .base import OutputTarget


class OutputRegistry:
    """Registry for output plugins."""

    _registry: dict[str, type[OutputTarget]] = {}

    @classmethod
    def register(cls, name: str, target_cls: type[OutputTarget]) -> None:
        """Register a new output target class."""
        if name in cls._registry:
            logger.warning(f"Output target '{name}' already registered. Overwriting.")
        cls._registry[name] = target_cls
        logger.debug(f"Registered output target '{name}'")

    @classmethod
    def get(cls, name: str) -> type[OutputTarget]:
        """Get an output target class by name."""
        if name not in cls._registry:
            raise KeyError(
                f"Output target '{name}' not found. Available: {list(cls._registry.keys())}"
            )
        return cls._registry[name]

    @classmethod
    def list_available(cls) -> list[str]:
        """List available output target names."""
        return list(cls._registry.keys())


# Global registry instance (if needed, but class methods are fine)
output_registry = OutputRegistry


def register_output(name: str) -> Callable[[type[OutputTarget]], type[OutputTarget]]:
    """Decorator to register an output target class."""

    def decorator(cls: type[OutputTarget]) -> type[OutputTarget]:
        OutputRegistry.register(name, cls)
        return cls

    return decorator
