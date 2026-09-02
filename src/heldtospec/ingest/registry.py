from typing import Any

from ..errors import PluginLoadError, PluginRegistrationError
from ..log import logger
from ..plugin_contract import DuplicatePolicy, discover_entry_points
from .base import DataSourceDefinition, DataSourcePlugin


class DataSourceRegistry:
    """Registry for data source plugins."""

    def __init__(self) -> None:
        self._plugins: list[DataSourcePlugin] = []
        self._plugin_names: dict[str, int] = {}
        self._discovered = False

    def register(
        self,
        plugin: DataSourcePlugin,
        *,
        name: str | None = None,
        override: bool = False,
    ) -> None:
        """Register a new data source plugin.

        Args:
            plugin: The plugin instance to register.
        """
        if not isinstance(plugin, DataSourcePlugin):
            raise TypeError(
                f"plugin must satisfy DataSourcePlugin, got {type(plugin).__name__}"
            )
        plugin_name = name or f"{type(plugin).__module__}.{type(plugin).__qualname__}"
        existing_index = self._plugin_names.get(plugin_name)
        if existing_index is not None:
            existing = self._plugins[existing_index]
            if type(existing) is type(plugin):
                return
            if not override:
                raise PluginRegistrationError(
                    f"Data-source plugin '{plugin_name}' is already registered by "
                    f"{type(existing).__module__}.{type(existing).__qualname__}; "
                    "pass override=True to replace it explicitly",
                    plugin_name=plugin_name,
                    entry_point="heldtospec.ingest",
                )
            self._plugins[existing_index] = plugin
            logger.warning("Explicitly replacing data-source plugin '%s'", plugin_name)
            return
        self._plugin_names[plugin_name] = len(self._plugins)
        self._plugins.append(plugin)
        logger.debug(f"Registered data source plugin: {plugin.__class__.__name__}")

    def discover_plugins(
        self, duplicate_policy: DuplicatePolicy = DuplicatePolicy.ERROR
    ) -> None:
        """Discover and register plugins from entry points."""
        if self._discovered:
            return

        for discovered in discover_entry_points(
            "heldtospec.ingest", duplicate_policy=duplicate_policy
        ):
            plugin_cls = discovered.load()
            if not isinstance(plugin_cls, type):
                raise PluginLoadError(
                    f"Data-source plugin '{discovered.name}' from "
                    f"{discovered.identity} must be a class",
                    plugin_name=discovered.name,
                    entry_point=f"{discovered.group}:{discovered.value}",
                )
            try:
                plugin: Any = plugin_cls()
            except Exception as error:
                raise PluginLoadError(
                    f"Failed to instantiate data-source plugin "
                    f"'{discovered.name}' from {discovered.identity}: {error}",
                    plugin_name=discovered.name,
                    entry_point=f"{discovered.group}:{discovered.value}",
                ) from error
            if not isinstance(plugin, DataSourcePlugin):
                raise PluginLoadError(
                    f"Data-source plugin '{discovered.name}' from "
                    f"{discovered.identity} does not satisfy DataSourcePlugin",
                    plugin_name=discovered.name,
                    entry_point=f"{discovered.group}:{discovered.value}",
                )
            self.register(
                plugin,
                name=discovered.name,
                override=duplicate_policy == DuplicatePolicy.REPLACE,
            )
            logger.info(
                "Registered data-source plugin '%s' from %s",
                discovered.name,
                discovered.identity,
            )

        self._discovered = True

    def get_plugin(self, source: DataSourceDefinition) -> DataSourcePlugin | None:
        """Find a plugin that can handle the given source.

        Args:
            source: The source definition.

        Returns:
            The first plugin that returns True for can_handle, or None if no match found.
        """
        resolved = self.resolve_plugin(source)
        return resolved[1] if resolved is not None else None

    def resolve_plugin(
        self, source: DataSourceDefinition
    ) -> tuple[str, DataSourcePlugin] | None:
        """Return the stable registration name and handler selected for a source."""
        self.discover_plugins()
        names_by_index = {index: name for name, index in self._plugin_names.items()}
        for index in range(len(self._plugins) - 1, -1, -1):
            plugin = self._plugins[index]
            try:
                if plugin.can_handle(source):
                    return (
                        names_by_index.get(
                            index,
                            f"{type(plugin).__module__}.{type(plugin).__qualname__}",
                        ),
                        plugin,
                    )
            except Exception as error:
                plugin_name = names_by_index.get(
                    index, f"{type(plugin).__module__}.{type(plugin).__qualname__}"
                )
                raise PluginLoadError(
                    f"Data-source plugin '{plugin_name}' failed while checking "
                    f"whether it handles {source.alias!r}: {error}",
                    plugin_name=plugin_name,
                    entry_point="heldtospec.ingest",
                ) from error

        return None


# Global registry instance
registry = DataSourceRegistry()


def register_source(
    plugin_cls: type[Any] | None = None,
    *,
    name: str | None = None,
    override: bool = False,
) -> Any:
    """Register a source class, with replacement requiring explicit opt-in."""

    def decorator(target: type[Any]) -> type[Any]:
        registry.register(target(), name=name, override=override)
        return target

    return decorator if plugin_cls is None else decorator(plugin_cls)
