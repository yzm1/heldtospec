from collections.abc import Callable
from importlib.metadata import entry_points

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

        # `entry_points(group=...)` is the selection API added in Python 3.10,
        # and `requires-python` is `>=3.10`, so it is always available.
        #
        # There used to be an `except TypeError` fallback here "for older
        # importlib_metadata or Python < 3.10". It was unreachable on every
        # supported interpreter - and it would not have worked if it had been
        # reached, because `EntryPoints` dropped the dict interface:
        #
        #   entry_points().get("quivra.outputs", [])
        #   AttributeError: 'EntryPoints' object has no attribute 'get'
        #
        # A fallback that cannot run, and crashes differently if it does, is
        # worse than no fallback: it turns a clear TypeError into a confusing
        # AttributeError.
        for ep in entry_points(group="quivra.outputs"):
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


# An alias to the class, not an instance - every method on OutputRegistry is a
# classmethod and the registry itself is class-level state, so there is nothing
# to instantiate. Named `output_registry` because that is how callers read.
output_registry = OutputRegistry


def register_output(name: str) -> Callable[[type[OutputTarget]], type[OutputTarget]]:
    """Decorator to register an output target class."""

    def decorator(cls: type[OutputTarget]) -> type[OutputTarget]:
        OutputRegistry.register(name, cls)
        return cls

    return decorator
