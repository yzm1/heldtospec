import sys
from typing import Any, Callable, Type

if sys.version_info >= (3, 10):
    from importlib.metadata import entry_points
else:
    from importlib_metadata import entry_points

from ..log import logger
from .base import OutputTarget


class OutputRegistry:
    """Registry for output plugins."""

    _registry: dict[str, type[OutputTarget]] = {}
    _plugins_loaded = False

    @classmethod
    def load_plugins(cls) -> None:
        """Discover and load plugins from entry points."""
        if cls._plugins_loaded:
            return

        try:
            # Python 3.10+ API
            eps = entry_points(group="quivra.outputs")
        except TypeError:
            # Fallback for older importlib_metadata or Python < 3.10
            eps = entry_points().get("quivra.outputs", [])

        for ep in eps:
            try:
                plugin_cls = ep.load()
                # Use the entry point name as the registration name
                cls.register(ep.name, plugin_cls)
                logger.info(f"Loaded output plugin '{ep.name}' from entry point.")
            except Exception as e:
                logger.error(f"Failed to load output plugin '{ep.name}': {e}")

        cls._plugins_loaded = True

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
        # Ensure plugins are loaded before lookup
        cls.load_plugins()

        if name not in cls._registry:
            raise KeyError(
                f"Output target '{name}' not found. Available: {list(cls._registry.keys())}"
            )
        return cls._registry[name]

    @classmethod
    def list_available(cls) -> list[str]:
        """List available output target names."""
        cls.load_plugins()
        return list(cls._registry.keys())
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
