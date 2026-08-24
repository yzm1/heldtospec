import importlib.metadata
from typing import TypeVar

from ..log import logger
from .base import DataSourceDefinition, DataSourcePlugin


class DataSourceRegistry:
    """Registry for data source plugins."""

    def __init__(self) -> None:
        self._plugins: list[DataSourcePlugin] = []
        self._discovered = False

    def register(self, plugin: DataSourcePlugin) -> None:
        """Register a new data source plugin.

        Args:
            plugin: The plugin instance to register.
        """
        self._plugins.append(plugin)
        logger.debug(f"Registered data source plugin: {plugin.__class__.__name__}")

    def discover_plugins(self) -> None:
        """Discover and register plugins from entry points."""
        if self._discovered:
            return

        # Load plugins registered via entry points
        # Group: quivra.ingest
        entry_points = importlib.metadata.entry_points(group="quivra.ingest")
        for ep in entry_points:
            try:
                plugin_cls = ep.load()
                # Instantiate the plugin
                plugin = plugin_cls()
                if isinstance(plugin, DataSourcePlugin):
                    self.register(plugin)
                else:
                    logger.warning(
                        f"Plugin {ep.name} does not implement DataSourcePlugin protocol"
                    )
            except Exception as e:
                logger.error(f"Failed to load data source plugin {ep.name}: {e}")

        self._discovered = True

    def get_plugin(self, source: DataSourceDefinition) -> DataSourcePlugin | None:
        """Find a plugin that can handle the given source.

        Args:
            source: The source definition.

        Returns:
            The first plugin that returns True for can_handle, or None if no match found.
        """
        # Ensure plugins are discovered
        self.discover_plugins()

        # Check registered plugins (LIFO or FIFO? FIFO seems safer for now, or maybe LIFO to allow overrides?)
        # Let's do LIFO to allow user plugins to override built-ins if registered later.
        for plugin in reversed(self._plugins):
            try:
                if plugin.can_handle(source):
                    return plugin
            except Exception as e:
                logger.warning(
                    f"Plugin {plugin.__class__.__name__} failed during can_handle check: {e}"
                )

        return None


# Global registry instance
registry = DataSourceRegistry()

_PluginClass = TypeVar("_PluginClass", bound=type[DataSourcePlugin])


def register_source(plugin_cls: _PluginClass) -> _PluginClass:
    """Decorator to register a data source plugin class."""
    registry.register(plugin_cls())
    return plugin_cls
