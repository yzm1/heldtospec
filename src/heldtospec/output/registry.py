from collections.abc import Callable

from ..errors import PluginLoadError, PluginRegistrationError
from ..log import logger
from ..plugin_contract import DuplicatePolicy, discover_entry_points
from .base import OutputTarget


class OutputRegistry:
    """Registry for output plugins."""

    _registry: dict[str, type[OutputTarget]] = {}
    _plugins_loaded = False

    @classmethod
    def load_plugins(
        cls, duplicate_policy: DuplicatePolicy = DuplicatePolicy.ERROR
    ) -> None:
        """Discover and load plugins from entry points."""
        if cls._plugins_loaded:
            return

        for plugin in discover_entry_points(
            "heldtospec.outputs", duplicate_policy=duplicate_policy
        ):
            plugin_cls = plugin.load()
            if not isinstance(plugin_cls, type) or not callable(
                getattr(plugin_cls, "write", None)
            ):
                raise PluginLoadError(
                    f"Output plugin '{plugin.name}' from {plugin.identity} must "
                    "be a class with a callable write(result, config) method",
                    plugin_name=plugin.name,
                    entry_point=f"{plugin.group}:{plugin.value}",
                )
            cls.register(
                plugin.name,
                plugin_cls,
                override=duplicate_policy == DuplicatePolicy.REPLACE,
            )
            logger.info(
                "Registered output plugin '%s' from %s",
                plugin.name,
                plugin.identity,
            )

        cls._plugins_loaded = True

    @classmethod
    def register(
        cls,
        name: str,
        target_cls: type[OutputTarget],
        *,
        override: bool = False,
    ) -> None:
        """Register a new output target class."""
        existing = cls._registry.get(name)
        if existing is not None and existing is not target_cls:
            if not override:
                raise PluginRegistrationError(
                    f"Output target '{name}' is already registered by "
                    f"{existing.__module__}.{existing.__qualname__}; pass "
                    "override=True to replace it explicitly",
                    plugin_name=name,
                    entry_point="heldtospec.outputs",
                )
            logger.warning("Explicitly replacing output target '%s'", name)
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


def register_output(
    name: str, *, override: bool = False
) -> Callable[[type[OutputTarget]], type[OutputTarget]]:
    """Decorator to register an output target class."""

    def decorator(cls: type[OutputTarget]) -> type[OutputTarget]:
        OutputRegistry.register(name, cls, override=override)
        return cls

    return decorator
